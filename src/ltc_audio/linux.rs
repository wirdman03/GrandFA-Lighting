//! Hardware-only ALSA capture. Enumerating procfs never loads libasound.
//! No device expression, plug-in name or path can come from an operator.
use super::{hex, invalid, Device, FRAMES, MAX_DEVICES, SAMPLE_RATE};
use std::{
    ffi::{c_long, c_ulong, CString},
    io,
};

const LIMIT: usize = 128 * 1024;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Address {
    card: u16,
    pcm: u16,
}
impl Address {
    fn hw(self) -> CString {
        CString::new(format!("hw:{},{}", self.card, self.pcm)).expect("numeric ALSA address")
    }
    fn matches(self, kind: i32, card: i32, pcm: u32) -> io::Result<()> {
        if kind != 0 || i32::from(self.card) != card || u32::from(self.pcm) != pcm {
            return Err(invalid("identité matérielle ALSA modifiée"));
        }
        Ok(())
    }
}

fn number(value: &str) -> io::Result<u16> {
    if value.len() <= 3 && value.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(number) = value.parse() {
            return Ok(number);
        }
    }
    Err(invalid("adresse ALSA incorrecte"))
}

fn parse(
    contents: &str,
    card_id: impl Fn(u16) -> io::Result<String>,
) -> io::Result<Vec<(Device, Address)>> {
    if contents.len() > LIMIT {
        return Err(invalid("inventaire ALSA excessif"));
    }
    let mut found = Vec::new();
    for line in contents.lines() {
        let mut fields = line.split(':').map(str::trim);
        let Some(address) = fields.next() else {
            continue;
        };
        let Some(id) = fields.next() else { continue };
        let Some(label) = fields.next() else { continue };
        let capture = fields.any(|field| {
            field
                .strip_prefix("capture ")
                .and_then(|count| number(count.trim()).ok())
                .is_some_and(|n| n > 0)
        });
        if !capture {
            continue;
        }
        let (card, pcm) = address
            .split_once('-')
            .ok_or_else(|| invalid("adresse ALSA incomplète"))?;
        let addr = Address {
            card: number(card)?,
            pcm: number(pcm)?,
        };
        if found.len() >= MAX_DEVICES {
            return Err(invalid("trop d’entrées ALSA"));
        }
        if found.iter().any(|(_, other)| *other == addr) {
            return Err(invalid("adresse ALSA ambiguë"));
        }
        let ident = card_id(addr.card)?;
        let ident = ident.trim();
        if ident.is_empty()
            || id.is_empty()
            || ident.len() + id.len() > 120
            || ident.chars().chain(id.chars()).any(char::is_control)
        {
            continue;
        }
        let key = format!(
            "alsa-{}-{}-{}-{}",
            addr.card,
            addr.pcm,
            hex(ident.as_bytes()),
            hex(id.as_bytes())
        );
        let name = format!(
            "{ident} {} ({},{})",
            if label.is_empty() { id } else { label },
            addr.card,
            addr.pcm
        );
        found.push((Device { id: key, name }, addr));
    }
    Ok(found)
}

fn params(buffer: c_ulong, period: c_ulong) -> io::Result<()> {
    if period == 0 || period > buffer || u128::from(buffer) >= u128::from(SAMPLE_RATE) / 10 {
        return Err(invalid("latence ALSA excessive"));
    }
    Ok(())
}

fn frames(code: c_long) -> io::Result<Option<usize>> {
    match code {
        -4 | -11 | 0 => Ok(None), // EINTR, EAGAIN or no samples
        count if (1..=FRAMES as c_long).contains(&count) => Ok(Some(count as usize)),
        _ => Err(io::Error::other(format!("lecture ALSA {code}"))),
    }
}

#[cfg(target_os = "linux")]
fn devices() -> io::Result<Vec<(Device, Address)>> {
    use std::{fs::File, io::Read};
    fn text(path: &str, limit: usize) -> io::Result<String> {
        let mut value = String::new();
        File::open(path)?
            .take(limit as u64 + 1)
            .read_to_string(&mut value)?;
        if value.len() > limit {
            return Err(invalid("identité ALSA trop longue"));
        }
        Ok(value)
    }
    let pcm = text("/proc/asound/pcm", LIMIT)?;
    parse(&pcm, |n| text(&format!("/proc/asound/card{n}/id"), 128))
}

#[cfg(target_os = "linux")]
pub(super) fn list() -> io::Result<Vec<Device>> {
    Ok(devices()?.into_iter().map(|(device, _)| device).collect())
}

#[cfg(target_os = "linux")]
pub(super) fn open(
    key: &str,
    channels: u8,
    state: std::sync::Arc<super::State>,
) -> io::Result<impl super::worker::Driver> {
    let (_, address) = devices()?
        .into_iter()
        .find(|(device, _)| device.id == key)
        .ok_or_else(|| invalid("entrée ALSA disparue"))?;
    native::create(address, key, channels, &state)
}

mod native {
    use super::super::{
        worker::{self, Chunk, Driver},
        State,
    };
    use super::*;
    use std::{
        ffi::{c_char, c_int, c_void, CStr},
        ptr,
        time::Instant,
    };

    type Handle = *mut c_void;
    type Open = unsafe extern "C" fn(*mut Handle, *const c_char, c_int, c_int) -> c_int;
    type Action = unsafe extern "C" fn(Handle) -> c_int;
    type Set = unsafe extern "C" fn(Handle, c_int, c_int, u32, u32, c_int, u32) -> c_int;
    type Get = unsafe extern "C" fn(Handle, *mut c_ulong, *mut c_ulong) -> c_int;
    type Read = unsafe extern "C" fn(Handle, *mut c_void, c_ulong) -> c_long;
    type Alloc = unsafe extern "C" fn(*mut Handle) -> c_int;
    type Free = unsafe extern "C" fn(Handle);
    type Info = unsafe extern "C" fn(Handle, Handle) -> c_int;
    type Card = unsafe extern "C" fn(*const c_void) -> c_int;
    type DeviceNumber = unsafe extern "C" fn(*const c_void) -> u32;

    #[cfg(target_os = "linux")]
    #[cfg_attr(not(target_env = "musl"), link(name = "dl"))]
    unsafe extern "C" {
        fn dlopen(file: *const c_char, flags: c_int) -> Handle;
        fn dlsym(handle: Handle, name: *const c_char) -> Handle;
        fn dlclose(handle: Handle) -> c_int;
    }

    #[cfg(target_os = "linux")]
    struct Library(Handle);
    #[cfg(target_os = "linux")]
    impl Library {
        fn load() -> io::Result<Self> {
            if cfg!(all(target_env = "musl", target_feature = "crt-static")) {
                return Err(io::Error::new(
                    io::ErrorKind::Unsupported,
                    "capture ALSA indisponible avec musl statique",
                ));
            }
            // SAFETY: fixed soname, RTLD_NOW | RTLD_LOCAL. Only on open.
            let handle = unsafe { dlopen(c"libasound.so.2".as_ptr(), 2) };
            if handle.is_null() {
                return Err(io::Error::new(
                    io::ErrorKind::Unsupported,
                    "libasound.so.2 indisponible",
                ));
            }
            Ok(Self(handle))
        }
        fn resolve(&self, name: &CStr) -> io::Result<Handle> {
            // SAFETY: valid loaded library and static NUL-terminated symbol.
            let symbol = unsafe { dlsym(self.0, name.as_ptr()) };
            if symbol.is_null() {
                return Err(io::Error::new(
                    io::ErrorKind::Unsupported,
                    "API ALSA incomplète",
                ));
            }
            Ok(symbol)
        }
    }
    #[cfg(target_os = "linux")]
    impl Drop for Library {
        fn drop(&mut self) {
            // SAFETY: all function pointers stay private to this owner. The
            // capture handle is closed before the library goes out of scope.
            unsafe {
                dlclose(self.0);
            }
        }
    }

    struct Api {
        open: Open,
        close: Action,
        start: Action,
        stop: Action,
        prepare: Action,
        set: Set,
        get: Get,
        read: Read,
        kind: Action,
        alloc: Alloc,
        free: Free,
        info: Info,
        card: Card,
        device: DeviceNumber,
        inventory: fn() -> io::Result<Vec<(Device, Address)>>,
        #[cfg(target_os = "linux")]
        _library: Option<Library>,
    }

    #[cfg(target_os = "linux")]
    impl Api {
        fn load() -> io::Result<Self> {
            let lib = Library::load()?;
            macro_rules! symbol {
                ($name:literal,$ty:ty) => {{
                    let pointer = lib.resolve($name)?;
                    // SAFETY: POSIX dlsym on a named function. Types exactly
                    // mirror ALSA's pcm.h, including signed and unsigned long
                    // frame counts. The Api retains lib through final close.
                    unsafe { std::mem::transmute::<Handle, $ty>(pointer) }
                }};
            }
            Ok(Self {
                open: symbol!(c"snd_pcm_open", Open),
                close: symbol!(c"snd_pcm_close", Action),
                start: symbol!(c"snd_pcm_start", Action),
                stop: symbol!(c"snd_pcm_drop", Action),
                prepare: symbol!(c"snd_pcm_prepare", Action),
                set: symbol!(c"snd_pcm_set_params", Set),
                get: symbol!(c"snd_pcm_get_params", Get),
                read: symbol!(c"snd_pcm_readi", Read),
                kind: symbol!(c"snd_pcm_type", Action),
                alloc: symbol!(c"snd_pcm_info_malloc", Alloc),
                free: symbol!(c"snd_pcm_info_free", Free),
                info: symbol!(c"snd_pcm_info", Info),
                card: symbol!(c"snd_pcm_info_get_card", Card),
                device: symbol!(c"snd_pcm_info_get_device", DeviceNumber),
                inventory: devices,
                _library: Some(lib),
            })
        }
    }
    fn check(code: c_int) -> io::Result<()> {
        if code < 0 {
            return Err(io::Error::other(format!("ALSA {code}")));
        }
        Ok(())
    }

    pub(super) struct Input {
        api: Api,
        handle: Handle,
        address: Address,
        key: String,
        channels: u8,
        started: bool,
    }

    #[cfg(target_os = "linux")]
    pub(super) fn create(
        address: Address,
        key: &str,
        channels: u8,
        state: &State,
    ) -> io::Result<Input> {
        acquire(Api::load()?, address, key, channels, state)
    }

    fn acquire(
        api: Api,
        address: Address,
        key: &str,
        channels: u8,
        state: &State,
    ) -> io::Result<Input> {
        let address_name = address.hw();
        let mut handle = ptr::null_mut();
        state.check()?;
        // SAFETY: writable handle, numeric hardware address. Capture only,
        // nonblocking, no format/rate/channel conversion or soft volume.
        check(unsafe { (api.open)(&mut handle, address_name.as_ptr(), 1, 0x000f_0001) })?;
        if handle.is_null() {
            return Err(invalid("entrée ALSA absente"));
        }
        let mut input = Input {
            api,
            handle,
            address,
            key: key.to_owned(),
            channels,
            started: false,
        };
        state.check()?;
        input.identity()?;
        let mut buffer = 0;
        let mut period = 0;
        let format = if cfg!(target_endian = "little") { 2 } else { 3 };
        // SAFETY: valid exclusive handle. S16 native endian, RW_INTERLEAVED,
        // exact rate, no resampling, request 40ms total device buffering.
        unsafe {
            check((input.api.set)(
                handle,
                format,
                3,
                channels.into(),
                SAMPLE_RATE,
                0,
                40_000,
            ))?;
            check((input.api.get)(handle, &mut buffer, &mut period))?;
        }
        params(buffer, period)?;
        input.health()?;
        state.check()?;
        // SAFETY: configured handle; neither call is retried after a loss.
        unsafe {
            check((input.api.prepare)(handle))?;
            check((input.api.start)(handle))?;
        }
        input.started = true;
        Ok(input)
    }

    impl Input {
        fn identity(&self) -> io::Result<()> {
            let mut info = ptr::null_mut();
            // SAFETY: ALSA owns this opaque struct. Free it exactly once
            // even when the device disappears during the query.
            unsafe {
                check((self.api.alloc)(&mut info))?;
                if info.is_null() {
                    return Err(invalid("informations ALSA absentes"));
                }
                let result = check((self.api.info)(self.handle, info)).and_then(|_| {
                    self.address.matches(
                        (self.api.kind)(self.handle),
                        (self.api.card)(info),
                        (self.api.device)(info),
                    )
                });
                (self.api.free)(info);
                result
            }
        }
        fn shutdown(&mut self) -> io::Result<()> {
            if self.handle.is_null() {
                return Ok(());
            }
            let handle = std::mem::replace(&mut self.handle, ptr::null_mut());
            // SAFETY: stop immediately without draining, then consume the
            // unique handle, including on partially configured streams.
            let stopped = if self.started {
                check(unsafe { (self.api.stop)(handle) })
            } else {
                Ok(())
            };
            let closed = check(unsafe { (self.api.close)(handle) });
            if closed.is_err() {
                worker::quarantine();
            }
            closed.and(stopped)
        }
    }
    impl Drop for Input {
        fn drop(&mut self) {
            let _ = self.shutdown();
        }
    }
    impl Driver for Input {
        fn read(&mut self, out: &mut [i16]) -> io::Result<Option<Chunk>> {
            let count = (out.len() / usize::from(self.channels)).min(FRAMES);
            // SAFETY: destination holds count * channels interleaved S16s.
            // This synchronous call never retains the slice pointer.
            let code =
                unsafe { (self.api.read)(self.handle, out.as_mut_ptr().cast(), count as c_ulong) };
            let actual = frames(code)?;
            if actual.is_some_and(|frames| frames > count) {
                return Err(invalid("lecture ALSA excessive"));
            }
            Ok(actual.map(|frames| Chunk {
                at: Instant::now(),
                frames,
            }))
        }
        fn health(&mut self) -> io::Result<()> {
            self.identity()?;
            if !(self.api.inventory)()?
                .iter()
                .any(|(d, addr)| d.id == self.key && *addr == self.address)
            {
                return Err(invalid("source ALSA disparue"));
            }
            Ok(())
        }
        fn close(mut self) -> io::Result<()> {
            self.shutdown()
        }
    }

    #[cfg(test)]
    mod simulation {
        use super::*;
        use std::cell::Cell;
        thread_local! {
            static CLOSED:Cell<usize>=const { Cell::new(0) };
            static STOPPED:Cell<usize>=const { Cell::new(0) };
            static READS:Cell<u8>=const { Cell::new(0) };
        }

        unsafe extern "C" fn open(
            handle: *mut Handle,
            name: *const c_char,
            direction: c_int,
            mode: c_int,
        ) -> c_int {
            if direction != 1 || mode != 0x000f_0001 || unsafe { CStr::from_ptr(name) } != c"hw:7,9"
            {
                return -22;
            }
            unsafe { *handle = ptr::NonNull::<u8>::dangling().as_ptr().cast() };
            0
        }
        unsafe extern "C" fn set(
            _: Handle,
            format: c_int,
            access: c_int,
            channels: u32,
            hz: u32,
            soft: c_int,
            latency: u32,
        ) -> c_int {
            let expected = if cfg!(target_endian = "little") { 2 } else { 3 };
            if (format, access, channels, hz, soft, latency) == (expected, 3, 2, 48_000, 0, 40_000)
            {
                0
            } else {
                -22
            }
        }
        unsafe extern "C" fn get(_: Handle, buffer: *mut c_ulong, period: *mut c_ulong) -> c_int {
            unsafe {
                *buffer = 1920;
                *period = 480;
            }
            0
        }
        unsafe extern "C" fn alloc(data: *mut Handle) -> c_int {
            unsafe { *data = ptr::NonNull::<u8>::dangling().as_ptr().cast() };
            0
        }
        unsafe extern "C" fn free(_: Handle) {}
        unsafe extern "C" fn info(_: Handle, _: Handle) -> c_int {
            0
        }
        unsafe extern "C" fn device(_: *const c_void) -> u32 {
            9
        }
        unsafe extern "C" fn card(_: *const c_void) -> c_int {
            7
        }
        unsafe extern "C" fn ok(_: Handle) -> c_int {
            0
        }
        unsafe extern "C" fn stop(_: Handle) -> c_int {
            STOPPED.set(STOPPED.get() + 1);
            0
        }
        unsafe extern "C" fn close(_: Handle) -> c_int {
            CLOSED.set(CLOSED.get() + 1);
            0
        }
        unsafe extern "C" fn read(_: Handle, out: *mut c_void, count: c_ulong) -> c_long {
            READS.set(READS.get() + 1);
            match READS.get() {
                1 => -11,
                2 if count == 480 => {
                    unsafe {
                        *out.cast::<i16>() = 77;
                        *out.cast::<i16>().add(1) = -78;
                    }
                    1
                }
                _ => -32,
            }
        }
        const ADDRESS: Address = Address { card: 7, pcm: 9 };

        fn api() -> Api {
            Api {
                open,
                close,
                start: ok,
                stop,
                prepare: ok,
                set,
                get,
                read,
                kind: ok,
                alloc,
                free,
                info,
                card,
                device,
                inventory: || {
                    Ok(vec![(
                        Device {
                            id: "selected".into(),
                            name: String::new(),
                        },
                        ADDRESS,
                    )])
                },
                #[cfg(target_os = "linux")]
                _library: None,
            }
        }

        #[test]
        fn alsa_table_never_recovers_in_place_or_starts_on_identity_change() {
            let state = State::new();
            let mut input = acquire(api(), ADDRESS, "selected", 2, &state).unwrap();
            let mut out = [0i16; 2 * FRAMES];
            assert!(input.read(&mut out).unwrap().is_none());
            assert_eq!(input.read(&mut out).unwrap().unwrap().frames, 1);
            assert_eq!(out[..2], [77, -78]);
            assert!(input.read(&mut out).is_err());
            assert_eq!(READS.get(), 3);
            input.close().unwrap();
            assert_eq!(STOPPED.get(), 1);
            assert_eq!(CLOSED.get(), 1);
            assert!(acquire(api(), ADDRESS, "changed", 2, &state).is_err());
            assert!(acquire(api(), ADDRESS, "selected", 1, &state).is_err());
            assert_eq!(STOPPED.get(), 1);
            assert_eq!(CLOSED.get(), 3);
            state.stop();
            assert!(acquire(api(), ADDRESS, "selected", 2, &state).is_err());
            assert_eq!(CLOSED.get(), 3);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn synthetic_proc_inventory_and_physical_identity() {
        let data = concat!(
            "00-00: Analog : A : playback 1 : capture 0\n",
            "01-03: USB Audio : Stéréo : playback 1 : capture 1\n",
            "02-11: ID : B : capture 2\n",
            "02-12: capture 7 : B : playback 1\n",
        );
        let found = parse(data, |card| Ok(format!("Card{card}\n"))).unwrap();
        assert_eq!(found.len(), 2);
        let (device, address) = &found[0];
        assert_eq!(device.name, "Card1 Stéréo (1,3)");
        assert_eq!(device.id, "alsa-1-3-4361726431-55534220417564696F");
        assert_eq!(address.hw().as_bytes(), b"hw:1,3");
        address.matches(0, 1, 3).unwrap();
        assert!(address.matches(0, 1, 2).is_err());
        assert!(address.matches(0, 0, 3).is_err());
        assert!(address.matches(1, 1, 3).is_err());
        assert!(address.matches(0, -1, 3).is_err());
        let changed = parse(data, |_| Ok("New".into())).unwrap();
        assert_ne!(changed[0].0.id, device.id);
        for bad in [
            "../-00: ID : A : capture 1",
            "1000-00: ID : A : capture 1",
            "0-01: ID : A : capture 1\n00-1: ID : B : capture 2",
        ] {
            assert!(parse(bad, |_| Ok("A".into())).is_err());
        }
        assert!(parse(&"A".repeat(LIMIT + 1), |_| Ok("A".into())).is_err());
        assert!(parse(data, |_| Err(invalid("carte absente"))).is_err());
    }

    #[test]
    fn alsa_partial_reads_errors_and_latency() {
        for count in 1..=FRAMES {
            assert_eq!(frames(count as c_long).unwrap(), Some(count));
        }
        for n in [-11, -4, 0] {
            assert_eq!(frames(n).unwrap(), None);
        }
        for n in [-32, -19, -86, 481, c_long::MIN, c_long::MAX] {
            assert!(frames(n).is_err());
        }
        params(1920, 480).unwrap();
        for (buffer, period) in [(0, 1), (1920, 0), (1920, 1921), (4800, 480)] {
            assert!(params(buffer, period).is_err());
        }
    }
}
