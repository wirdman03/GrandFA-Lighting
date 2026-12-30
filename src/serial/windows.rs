//! USB Pro or direct DMX over an explicitly named Windows COM port. Only the
//! worker owns the device. Tests replace the entire kernel32 boundary.
use lanterne::{
    engine::Engine,
    usb_dmx::{Decoder, Writer, PACKET_BYTES},
};
use std::{
    collections::{BTreeMap, VecDeque},
    ffi::OsString,
    io::{self, Read, Write},
    sync::{
        atomic::{AtomicBool, AtomicU64, AtomicU8, Ordering},
        mpsc, Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};

mod direct;
mod survey;

const MAX_COM: u16 = 4096;
const STALL: Duration = Duration::from_millis(100);
const QUEUE: usize = 16;
const HEALTHY: u8 = 0;
const READ: u8 = 1;
const WRITE: u8 = 2;
const INTERRUPTED: u8 = 3;
const BLOCKED: u8 = 4;
const DRIVER: u8 = 5;
type Reply = Result<String, String>;
type Mapping = (u16, u16);

fn selection(mut args: impl Iterator<Item = OsString>) -> io::Result<Option<(bool, String)>> {
    let input = match args.next().as_deref().and_then(|s| s.to_str()) {
        Some("--dmx-pro-rx") => true,
        Some("--dmx-pro-tx") => false,
        _ => return Ok(None),
    };
    let name = args
        .next()
        .and_then(|s| s.into_string().ok())
        .filter(|_| args.next().is_none())
        .ok_or_else(|| io::Error::other("un seul nom de port COM attendu"))?;
    if !valid_com(&name) {
        return Err(io::Error::other("port local COM1 à COM4096 attendu"));
    }
    Ok(Some((input, name)))
}

fn valid_com(name: &str) -> bool {
    name.len() <= 7
        && name.strip_prefix("COM").is_some_and(|digits| {
            !digits.starts_with('0')
                && digits.bytes().all(|c| c.is_ascii_digit())
                && digits
                    .parse::<u16>()
                    .is_ok_and(|n| (1..=MAX_COM).contains(&n))
        })
}

// QueryDosDeviceW returns a MULTI_SZ. Only the first mapping is current.
// Reject aliases to file paths, redirects, UNC shares and nested namespaces.
fn local_target(raw: &[u16]) -> io::Result<String> {
    let target = raw
        .iter()
        .position(|&b| b == 0)
        .and_then(|n| String::from_utf16(&raw[..n]).ok())
        .filter(|s| {
            s.strip_prefix(r"\Device\").is_some_and(|id| {
                !id.is_empty()
                    && id.len() <= 128
                    && id
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
            })
        })
        .ok_or_else(|| io::Error::other("cible série locale incorrecte"))?;
    Ok(target)
}

// DCB and COMMTIMEOUTS from winbase.h. Windows bitfields in DCB occupy
// one DWORD between BaudRate and wReserved, on both MSVC and GNU targets.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
#[repr(C)]
struct Dcb {
    length: u32,
    baud: u32,
    flags: u32,
    reserved: u16,
    xon_limit: u16,
    xoff_limit: u16,
    width: u8,
    parity: u8,
    stop: u8,
    xon: u8,
    xoff: u8,
    error: u8,
    eof: u8,
    event: u8,
    reserved1: u16,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
#[repr(C)]
struct Timeouts {
    read_interval: u32,
    read_multiplier: u32,
    read_constant: u32,
    write_multiplier: u32,
    write_constant: u32,
}

const _: () = {
    assert!(std::mem::size_of::<Dcb>() == 28);
    assert!(std::mem::align_of::<Dcb>() == 4);
    assert!(std::mem::offset_of!(Dcb, flags) == 8);
    assert!(std::mem::offset_of!(Dcb, width) == 18);
    assert!(std::mem::offset_of!(Dcb, xon) == 21);
    assert!(std::mem::offset_of!(Dcb, reserved1) == 26);
    assert!(std::mem::size_of::<Timeouts>() == 20);
    assert!(std::mem::offset_of!(Timeouts, write_constant) == 16);
};

const TIMEOUTS: Timeouts = Timeouts {
    // MAXDWORD, 0, 0 returns immediately, including a successful zero read.
    read_interval: u32::MAX,
    read_multiplier: 0,
    read_constant: 0,
    write_multiplier: 0,
    write_constant: 20,
};

impl Dcb {
    fn binary(mut self) -> io::Result<Self> {
        if self.length != std::mem::size_of::<Self>() as u32 || self.xon == self.xoff {
            return Err(io::Error::other("réglages COM non restaurables"));
        }
        // ENTTEC's VCP ignores the selected baud rate. Preserve the
        // caller's value and static DTR/RTS levels. Do not enable any
        // handshake, null elimination, parity filtering or text handling.
        let static_pin = |shift: u32| {
            if (self.flags >> shift) & 3 == 1 {
                1u32 << shift
            } else {
                0
            }
        };
        self.flags = (self.flags & !0x7FFF) | 1 | static_pin(4) | static_pin(12);
        self.width = 8;
        self.parity = 0;
        self.stop = 0;
        Ok(self)
    }
}

trait Api: Read + Write + Send + 'static {
    fn state(&self) -> io::Result<Dcb>;
    fn timeouts(&self) -> io::Result<Timeouts>;
    fn set_state(&mut self, config: &Dcb) -> io::Result<()>;
    fn set_timeouts(&mut self, config: &Timeouts) -> io::Result<()>;
    fn verify(&self) -> io::Result<()>;
    fn purge(&mut self, input: bool) -> io::Result<()>;
    fn check(&mut self) -> io::Result<()>;
}

// Roll back even a partly successful initialization. Each parameter group
// is restored independently. The OS handle is then closed by File's Drop.
struct Device<A: Api> {
    api: A,
    input: bool,
    saved: Dcb,
    timeouts: Timeouts,
    restore_state: bool,
    restore_timeouts: bool,
    transferred: usize,
}

impl<A: Api> Device<A> {
    fn new(api: A, input: bool) -> io::Result<Self> {
        api.verify()?;
        let saved = api.state()?;
        let requested = saved.binary()?;
        let timeouts = api.timeouts()?;
        let mut port = Self {
            api,
            input,
            saved,
            timeouts,
            restore_state: false,
            restore_timeouts: false,
            transferred: 0,
        };
        port.restore_state = true;
        port.api.set_state(&requested)?;
        port.restore_timeouts = true;
        port.api.set_timeouts(&TIMEOUTS)?;
        port.confirm(requested)?;
        Ok(port)
    }

    fn confirm(&self, requested: Dcb) -> io::Result<()> {
        let actual = self.api.state()?;
        if (
            actual.width,
            actual.parity,
            actual.stop,
            actual.flags & 0x7FFF,
        ) != (8, 0, 0, requested.flags & 0x7FFF)
            || self.api.timeouts()? != TIMEOUTS
        {
            return Err(io::Error::other("format ou délais série non confirmés"));
        }
        self.api.verify()
    }

    fn restore(&mut self) -> io::Result<()> {
        let times = if std::mem::take(&mut self.restore_timeouts) {
            self.api.set_timeouts(&self.timeouts)
        } else {
            Ok(())
        };
        let state = if std::mem::take(&mut self.restore_state) {
            self.api.set_state(&self.saved)
        } else {
            Ok(())
        };
        times.and(state)
    }

    fn arm(&mut self) -> io::Result<()> {
        self.api.verify()?;
        self.api.purge(self.input)?;
        self.api.check()
    }
}

impl<A: Api> Drop for Device<A> {
    fn drop(&mut self) {
        if let Err(e) = self.restore() {
            // The supervising process may already have closed its stderr.
            // A failed diagnostic must not panic during resource cleanup.
            let _ = writeln!(
                io::stderr().lock(),
                "USB COM restauration incomplète ({})",
                e.kind()
            );
        }
    }
}

impl<A: Api> Read for Device<A> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        if !self.input {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        if buf.is_empty() {
            return Ok(0);
        }
        let n = self.api.read(buf)?;
        self.api.check()?;
        if n > buf.len() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        if n == 0 {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        Ok(n)
    }
}

impl<A: Api> Write for Device<A> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.input {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        if buf.is_empty() {
            return Ok(0);
        }
        if self.transferred >= PACKET_BYTES || buf.len() > PACKET_BYTES - self.transferred {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let n = self.api.write(buf)?;
        self.api.check()?;
        if n == 0 {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        if n > buf.len() {
            return Err(io::ErrorKind::InvalidData.into());
        }
        self.transferred += n;
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        // No userspace buffering. FlushFileBuffers on a COM handle is
        // potentially unlimited and ignores configured write deadlines.
        self.api.check()?;
        self.transferred = 0;
        Ok(())
    }
}

#[cfg(all(windows, not(test)))]
mod native {
    use super::*;
    use std::{
        fs::File,
        os::windows::io::{AsRawHandle, FromRawHandle, RawHandle},
        ptr::{null, null_mut},
    };

    #[link(name = "kernel32")]
    extern "system" {
        fn QueryDosDeviceW(name: *const u16, buffer: *mut u16, capacity: u32) -> u32;
        fn CreateFileW(
            path: *const u16,
            access: u32,
            sharing: u32,
            security: *const std::ffi::c_void,
            creation: u32,
            flags: u32,
            template: RawHandle,
        ) -> RawHandle;
        fn GetFileType(file: RawHandle) -> u32;
        fn SetCommBreak(file: RawHandle) -> i32;
        fn ClearCommBreak(file: RawHandle) -> i32;
        fn GetCommState(file: RawHandle, state: *mut Dcb) -> i32;
        fn SetCommState(file: RawHandle, state: *const Dcb) -> i32;
        fn GetCommTimeouts(file: RawHandle, times: *mut Timeouts) -> i32;
        fn SetCommTimeouts(file: RawHandle, times: *const Timeouts) -> i32;
        fn PurgeComm(file: RawHandle, flags: u32) -> i32;
        fn ClearCommError(file: RawHandle, errors: *mut u32, status: *mut std::ffi::c_void) -> i32;
    }

    const GENERIC_READ: u32 = 0x8000_0000;
    const GENERIC_WRITE: u32 = 0x4000_0000;
    const OPEN_EXISTING: u32 = 3;
    const FILE_TYPE_CHAR: u32 = 2;
    const PURGE_RXCLEAR: u32 = 8;
    const PURGE_TXCLEAR: u32 = 4;

    fn success(ok: i32) -> io::Result<()> {
        if ok == 0 {
            Err(io::Error::last_os_error())
        } else {
            Ok(())
        }
    }

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain([0]).collect()
    }

    fn mapping(name: &[u16]) -> io::Result<String> {
        // SAFETY: the only caller supplies a validated, nonempty COM name
        // with a trailing zero. A null name (enumeration) is never passed.
        // Capacity is the number of writable UTF-16 code units in buffer.
        let mut buffer = [0u16; 1024];
        let n = unsafe { QueryDosDeviceW(name.as_ptr(), buffer.as_mut_ptr(), buffer.len() as u32) };
        if n == 0 {
            return Err(io::Error::last_os_error());
        }
        let slice = buffer.get(..n as usize).ok_or(io::ErrorKind::InvalidData)?;
        local_target(slice)
    }

    pub(super) fn enumerate() -> io::Result<Vec<(String, String)>> {
        // Query the local DOS namespace once, without opening a handle.
        // Retain only direct COM mappings with a validated numeric suffix.
        let mut buffer = vec![0u16; 65536];
        // SAFETY: NULL requests a MULTI_SZ, buffer has capacity in UTF-16 units.
        let n = unsafe { QueryDosDeviceW(null(), buffer.as_mut_ptr(), buffer.len() as u32) };
        if n == 0 {
            return Err(io::Error::last_os_error());
        }
        let mut rows = Vec::new();
        for raw in buffer
            .get(..n as usize)
            .ok_or(io::ErrorKind::InvalidData)?
            .split(|x| *x == 0)
        {
            if raw.len() < 4 || raw.len() > 7 {
                continue;
            }
            let Ok(name) = String::from_utf16(raw) else {
                continue;
            };
            if !valid_com(&name) {
                continue;
            }
            if let Ok(target) = mapping(&wide(&name)) {
                rows.push((name, target));
            }
        }
        Ok(rows)
    }

    pub(super) struct Kernel {
        file: File,
        name: Vec<u16>,
        target: String,
    }

    pub(super) fn open(name: &str, input: bool, expected: Option<&str>) -> io::Result<Kernel> {
        let path = wide(&format!(r"\\.\{name}"));
        let name = wide(name);
        let target = mapping(&name)?;
        if expected.is_some_and(|value| value != target) {
            return Err(io::Error::other("port COM remplacé"));
        }
        let access = if input {
            GENERIC_READ
        } else {
            GENERIC_READ | GENERIC_WRITE
        };
        // SAFETY: the path is constructed here from a validated COM name,
        // NUL-terminated and live for this call. Synchronous, exclusive,
        // non-inheritable handle. Neither a new file nor a template is used.
        let handle = unsafe {
            CreateFileW(
                path.as_ptr(),
                access,
                0,
                null(),
                OPEN_EXISTING,
                0,
                null_mut(),
            )
        };
        if handle == (-1isize as RawHandle) || handle.is_null() {
            return Err(io::Error::last_os_error());
        }
        // SAFETY: the fresh valid handle is transferred exactly once.
        // File owns and closes it on every subsequent success/error path.
        let file = unsafe { File::from_raw_handle(handle) };
        Ok(Kernel { file, name, target })
    }

    impl Api for Kernel {
        fn verify(&self) -> io::Result<()> {
            // SAFETY: the File borrow keeps the handle live. Character
            // type alone is insufficient. Require the same direct mapping
            // and successful serial-only GetCommState/GetCommTimeouts too.
            let kind = unsafe { GetFileType(self.file.as_raw_handle()) };
            if kind != FILE_TYPE_CHAR || mapping(&self.name)? != self.target {
                return Err(io::Error::other("port série absent ou remplacé"));
            }
            Ok(())
        }

        fn state(&self) -> io::Result<Dcb> {
            let mut dcb = Dcb {
                length: std::mem::size_of::<Dcb>() as u32,
                ..Dcb::default()
            };
            // SAFETY: initialized, ABI-checked writable DCB for a synchronous
            // call. GetCommState does not retain the pointer or handle.
            success(unsafe { GetCommState(self.file.as_raw_handle(), &mut dcb) })?;
            Ok(dcb)
        }

        fn timeouts(&self) -> io::Result<Timeouts> {
            let mut times = Timeouts::default();
            // SAFETY: five initialized DWORDs live throughout this call.
            success(unsafe { GetCommTimeouts(self.file.as_raw_handle(), &mut times) })?;
            Ok(times)
        }

        fn set_state(&mut self, config: &Dcb) -> io::Result<()> {
            // SAFETY: the kernel reads one initialized DCB synchronously.
            success(unsafe { SetCommState(self.file.as_raw_handle(), config) })
        }

        fn set_timeouts(&mut self, config: &Timeouts) -> io::Result<()> {
            // SAFETY: the kernel reads five initialized DWORDs synchronously.
            success(unsafe { SetCommTimeouts(self.file.as_raw_handle(), config) })
        }

        fn check(&mut self) -> io::Result<()> {
            let mut errors = 0u32;
            // SAFETY: writable DWORD with an optional null COMSTAT. The
            // guard owns the handle for the lifetime of this synchronous call.
            success(unsafe { ClearCommError(self.file.as_raw_handle(), &mut errors, null_mut()) })?;
            if errors != 0 {
                return Err(io::Error::other("erreur de transmission série"));
            }
            Ok(())
        }

        fn purge(&mut self, input: bool) -> io::Result<()> {
            // SAFETY: the sole owner issues only synchronous I/O, so no
            // OVERLAPPED requests exist. Discard only the selected direction.
            let flags = if input { PURGE_RXCLEAR } else { PURGE_TXCLEAR };
            success(unsafe { PurgeComm(self.file.as_raw_handle(), flags) })
        }
    }

    impl direct::Control for Kernel {
        fn status(&mut self) -> io::Result<(u32, direct::ComStat)> {
            let mut errors = 0;
            let mut stat = direct::ComStat::default();
            // SAFETY: the File owns this live handle. Both outputs are writable
            // and ABI-checked, and neither pointer outlives the synchronous call.
            success(unsafe {
                ClearCommError(
                    self.file.as_raw_handle(),
                    &mut errors,
                    std::ptr::from_mut(&mut stat).cast(),
                )
            })?;
            Ok((errors, stat))
        }

        fn signal(&mut self, active: bool) -> io::Result<()> {
            let handle = self.file.as_raw_handle();
            // SAFETY: the exclusively owned serial handle remains open for
            // the duration of each call. Neither function retains a pointer.
            success(unsafe {
                if active {
                    SetCommBreak(handle)
                } else {
                    ClearCommBreak(handle)
                }
            })
        }
    }

    impl Read for Kernel {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.file.read(buf)
        }
    }
    impl Write for Kernel {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.file.write(buf)
        }
        fn flush(&mut self) -> io::Result<()> {
            self.check()
        }
    }
}

struct Frame {
    epoch: u64,
    at: Instant,
    len: usize,
    data: [u8; 512],
}

struct Completed {
    epoch: u64,
    completed_at: Instant,
    sent: u64,
    packet: [u8; PACKET_BYTES],
}

fn read_count(counter: &AtomicU64) -> u64 {
    counter.load(Ordering::Relaxed)
}
fn inc(counter: &AtomicU64, n: u64) {
    let _ = counter.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |v| {
        Some(v.saturating_add(n))
    });
}

struct Shared {
    input: bool,
    stop: AtomicBool,
    desired: AtomicU64, // zero immediately revokes an active or pending generation
    active: AtomicU64,  // published only once the device purge succeeds
    fault: AtomicU8,
    survey: survey::Gate,
    incoming: Mutex<VecDeque<Frame>>,
    outgoing: Mutex<Option<Frame>>,
    completed: Mutex<Option<Completed>>,
    published: AtomicBool,
    sent: AtomicU64,
    dropped: AtomicU64,
    skipped: AtomicU64,
    blocked: AtomicU64,
    received: AtomicU64,
    applied: AtomicU64,
    ignored: AtomicU64,
    invalid: AtomicU64,
}
impl Shared {
    fn new(input: bool) -> Self {
        Self {
            input,
            stop: AtomicBool::new(false),
            desired: AtomicU64::new(0),
            active: AtomicU64::new(0),
            fault: AtomicU8::new(HEALTHY),
            survey: survey::Gate::default(),
            incoming: Mutex::new(VecDeque::with_capacity(QUEUE)),
            outgoing: Mutex::new(None),
            completed: Mutex::new(None),
            published: AtomicBool::new(false),
            sent: AtomicU64::new(0),
            dropped: AtomicU64::new(0),
            skipped: AtomicU64::new(0),
            blocked: AtomicU64::new(0),
            received: AtomicU64::new(0),
            applied: AtomicU64::new(0),
            ignored: AtomicU64::new(0),
            invalid: AtomicU64::new(0),
        }
    }

    fn ready(&self) -> bool {
        !self.stop.load(Ordering::Acquire) && self.fault.load(Ordering::Acquire) == HEALTHY
    }

    fn enabled(&self, epoch: u64) -> bool {
        epoch != 0
            && self.ready()
            && self.desired.load(Ordering::Acquire) == epoch
            && self.active.load(Ordering::Acquire) == epoch
    }

    fn fail(&self, reason: u8) {
        let _ = self
            .fault
            .compare_exchange(HEALTHY, reason, Ordering::AcqRel, Ordering::Acquire);
        self.desired.store(0, Ordering::Release);
        self.active.store(0, Ordering::Release);
    }

    fn last(&self, epoch: u64, universe: u16) -> Result<super::Transmission, &'static str> {
        if !self.ready() {
            return Err(super::FAULT);
        }
        if self.input || !self.enabled(epoch) {
            return Err(super::NO_OUTPUT);
        }
        let slot = self.completed.try_lock().map_err(|_| super::NO_FRAME)?;
        let sample = slot
            .as_ref()
            .filter(|s| s.epoch == epoch && self.published.load(Ordering::Acquire))
            .ok_or(super::NO_FRAME)?;
        let frame = super::Transmission {
            universe,
            sent: sample.sent,
            completed_at: sample.completed_at,
            packet: sample.packet,
        };
        drop(slot);
        self.enabled(epoch).then_some(frame).ok_or(super::NO_OUTPUT)
    }

    fn status(&self, mapping: Option<Mapping>) -> String {
        let mode = if self.input { "IN" } else { "OUT" };
        let mapping = mapping.filter(|_| self.enabled(self.active.load(Ordering::Acquire)));
        let (src, u) = mapping.unwrap_or_default();
        let fault = match self.fault.load(Ordering::Acquire) {
            HEALTHY => "-",
            READ => "READ",
            WRITE => "WRITE",
            INTERRUPTED => "INTERRUPTED",
            BLOCKED => "STALL",
            _ => "DRIVER",
        };
        format!("USB STATUS mode={mode} armed={} source={src} universe={u} fault={fault} sent={} dropped={} blocked={} received={} applied={} ignored={} invalid={}",
             mapping.is_some(),read_count(&self.sent),read_count(&self.dropped).saturating_add(read_count(&self.skipped)),
             read_count(&self.blocked),read_count(&self.received),read_count(&self.applied),read_count(&self.ignored),
             read_count(&self.invalid))
    }

    fn accept(&self, epoch: u64, slots: &[u8], at: Instant) {
        if !self.enabled(epoch) {
            return;
        }
        let Ok(mut queue) = self.incoming.lock() else {
            self.fail(DRIVER);
            return;
        };
        if queue.len() >= QUEUE {
            queue.pop_front();
            inc(&self.skipped, 1)
        }
        let mut data = [0; 512];
        data[..slots.len()].copy_from_slice(slots);
        queue.push_back(Frame {
            epoch,
            at,
            len: slots.len(),
            data,
        });
    }

    fn flush_mail(&self) {
        let mut queue = self.incoming.lock().unwrap_or_else(|e| e.into_inner());
        inc(&self.skipped, queue.len() as u64);
        queue.clear();
        drop(queue);
        if self
            .outgoing
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .take()
            .is_some()
        {
            inc(&self.skipped, 1);
        }
    }
}

use super::Ack;

enum Action {
    Arm(u64, Mapping),
    Off,
}
struct Order {
    action: Action,
    ack: Ack,
}

struct Driver<A: Api> {
    device: Device<A>,
    shared: Arc<Shared>,
    epoch: u64,
    writer: Writer,
    decoder: Decoder,
    stalled: Option<Instant>,
}

impl<A: Api> Driver<A> {
    fn new(device: Device<A>, shared: Arc<Shared>) -> Self {
        Self {
            device,
            shared,
            epoch: 0,
            writer: Writer::default(),
            decoder: Decoder::default(),
            stalled: None,
        }
    }

    // Neither side waits for this diagnostic. Hide an obsolete snapshot
    // on contention and retry even when no new frame follows.
    fn publish(&self) {
        let Some((completed_at, packet)) = self.writer.completed_with_time() else {
            return;
        };
        let port = &self.shared;
        let sent = self.writer.stats().sent;
        if let Ok(mut slot) = port.completed.try_lock() {
            *slot = Some(Completed {
                epoch: self.epoch,
                sent,
                completed_at,
                packet: *packet,
            });
            port.published.store(true, Ordering::Release);
        } else {
            port.published.store(false, Ordering::Release);
        }
        port.sent.store(sent, Ordering::Relaxed);
    }

    fn counts(&self) {
        let w = self.writer.stats();
        let r = self.decoder.stats();
        self.shared.sent.store(w.sent, Ordering::Relaxed);
        self.shared.dropped.store(w.dropped, Ordering::Relaxed);
        self.shared.blocked.store(w.blocked, Ordering::Relaxed);
        self.shared.received.store(r.frames, Ordering::Relaxed);
        self.shared.invalid.store(
            r.bad_length
                .saturating_add(r.bad_end)
                .saturating_add(r.bad_status)
                .saturating_add(r.other_start_codes)
                .saturating_add(r.truncated),
            Ordering::Relaxed,
        );
    }

    fn retire(&mut self) {
        let port = &self.shared;
        port.active.store(0, Ordering::Release);
        port.published.store(false, Ordering::Release);
        let was_active = std::mem::take(&mut self.epoch) != 0;
        self.decoder.reset();
        if self.writer.pending() > 0 {
            // A queued image which never started is safe to discard. When
            // exactly one complete frame was accepted, pump may only run
            // our local check. Device::write rejects further data at that
            // boundary. An actual partial prefix retires the source.
            match self.device.transferred {
                0 => (),
                PACKET_BYTES => {
                    if self.writer.pump(&mut self.device).is_err() {
                        port.fail(WRITE)
                    }
                }
                _ => port.fail(INTERRUPTED),
            }
        }
        self.writer.reset();
        self.stalled = None;
        port.flush_mail();
        if was_active && self.device.api.purge(port.input).is_err() {
            port.fail(if port.input { READ } else { WRITE });
        }
        self.counts();
    }

    fn command(&mut self, order: Order) {
        match order.action {
            Action::Off => {
                self.retire();
                order.ack.finish(Ok(self.shared.status(None)));
            }
            Action::Arm(epoch, mapping) => {
                self.retire();
                let port = &self.shared;
                if !port.ready() || port.desired.load(Ordering::Acquire) != epoch {
                    order.ack.finish(Err("armement USB annulé".into()));
                    return;
                }
                if self.device.arm().is_err() {
                    port.fail(if port.input { READ } else { WRITE });
                    order
                        .ack
                        .finish(Err("port USB indisponible à l’armement".into()));
                    return;
                }
                self.epoch = epoch;
                port.active.store(epoch, Ordering::Release);
                if !port.enabled(epoch) {
                    self.retire();
                    order.ack.finish(Err("armement USB interrompu".into()));
                } else {
                    order.ack.finish(Ok(port.status(Some(mapping))));
                }
            }
        }
    }

    fn input(&mut self) {
        let mut bytes = [0; 4096];
        let shared = &self.shared;
        let epoch = self.epoch;
        for _ in 0..4 {
            if !shared.enabled(epoch) {
                break;
            }
            match self.device.read(&mut bytes) {
                Ok(n) => {
                    let at = Instant::now();
                    self.decoder
                        .feed(&bytes[..n], |slots| shared.accept(epoch, slots, at));
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => {
                    shared.fail(READ);
                    break;
                }
            }
        }
        self.counts();
    }

    fn output(&mut self, now: Instant) {
        let port = &self.shared;
        if !port.published.load(Ordering::Relaxed) {
            self.publish();
        }
        let frame = port
            .outgoing
            .try_lock()
            .ok()
            .and_then(|mut slot| slot.take());
        if let Some(frame) = frame {
            if frame.epoch != self.epoch || now.saturating_duration_since(frame.at) >= STALL {
                inc(&port.skipped, 1);
            } else {
                self.writer.queue(&frame.data);
            }
        }
        for _ in 0..4 {
            if !port.enabled(self.epoch) || self.writer.pending() == 0 {
                break;
            }
            let attempt = now.max(Instant::now());
            if attempt.saturating_duration_since(*self.stalled.get_or_insert(attempt)) >= STALL {
                port.fail(BLOCKED);
                break;
            }
            let before = self.writer.stats();
            let result = self.writer.pump(&mut self.device);
            // Publish before a following write can enter the COM driver.
            // Counters saturate, but the most recent bytes must keep changing.
            if self.writer.stats().sent != before.sent || before.sent == u64::MAX {
                self.publish();
            }
            match result {
                Err(_) => {
                    port.fail(WRITE);
                    break;
                }
                Ok(true) => {
                    self.stalled = None;
                    break;
                }
                Ok(false) if self.writer.stats().sent != before.sent => self.stalled = None,
                Ok(false) if self.writer.stats().blocked != before.blocked => break,
                Ok(false) => (),
            }
        }
        self.counts();
    }

    fn step(&mut self) {
        if self.epoch == 0 {
            return;
        }
        if !self.shared.enabled(self.epoch) {
            self.retire();
            return;
        }
        if self.shared.input {
            self.input()
        } else {
            self.output(Instant::now())
        }
    }
}

impl<A: Api> Drop for Driver<A> {
    fn drop(&mut self) {
        if !self.shared.stop.load(Ordering::Acquire) {
            self.shared.fail(DRIVER)
        }
        self.retire();
    }
}

/// A capability for an already-open output, never an owner of the COM device.
#[derive(Clone)]
pub(super) struct SurveyHandle {
    shared: Arc<Shared>,
    tx: mpsc::SyncSender<survey::Request>,
    wake: thread::Thread,
}

impl SurveyHandle {
    pub(super) fn query(
        &self,
        query: super::widget::Query,
        cancel: Arc<AtomicBool>,
    ) -> Result<super::widget::Reading, String> {
        survey::request(self, query, cancel)
    }
}

struct Worker {
    shared: Arc<Shared>,
    tx: mpsc::SyncSender<Order>,
    surveys: mpsc::SyncSender<survey::Request>,
    closed: mpsc::Receiver<()>,
    handle: Option<thread::JoinHandle<()>>,
}

impl Worker {
    fn start<A: Api>(api: A, input: bool) -> io::Result<Self> {
        let shared = Arc::new(Shared::new(input));
        let device = Device::new(api, input)?;
        let mut driver = Driver::new(device, shared.clone());
        let (tx, rx) = mpsc::sync_channel(2);
        let (surveys, pending) = mpsc::sync_channel::<survey::Request>(1);
        let (finished, closed) = mpsc::sync_channel(1);
        let handle = thread::Builder::new()
            .name("USB Pro COM".into())
            .spawn(move || {
                while driver.shared.ready() {
                    match rx.try_recv() {
                        Ok(order) => driver.command(order),
                        Err(mpsc::TryRecvError::Disconnected) => break,
                        Err(mpsc::TryRecvError::Empty) => (),
                    }
                    driver.step();
                    if driver.epoch == 0 {
                        if let Ok(request) = pending.try_recv() {
                            request.execute(&mut driver);
                        }
                    }
                    if !driver.shared.ready() {
                        break;
                    }
                    let ms = if driver.epoch == 0 { 50 } else { 1 };
                    thread::park_timeout(Duration::from_millis(ms));
                }
                drop(pending);
                drop(driver);
                drop(rx);
                let _ = finished.try_send(());
            })?;
        Ok(Self {
            shared,
            tx,
            surveys,
            closed,
            handle: Some(handle),
        })
    }

    fn wake(&self) {
        if let Some(handle) = &self.handle {
            handle.thread().unpark();
        }
    }

    fn enqueue(&self, action: Action, done: impl FnOnce(Reply) + Send + 'static) {
        let ack = Ack(Some(Box::new(done)));
        match self.tx.try_send(Order { action, ack }) {
            Ok(()) => self.wake(),
            Err(mpsc::TrySendError::Full(order)) => {
                self.shared.desired.store(0, Ordering::Release);
                self.wake();
                order.ack.finish(Err("commande USB en attente".into()));
            }
            Err(mpsc::TrySendError::Disconnected(order)) => {
                self.shared.fail(DRIVER);
                order.ack.finish(Err("pilote USB arrêté".into()));
            }
        }
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.shared.desired.store(0, Ordering::Release);
        self.shared.stop.store(true, Ordering::Release);
        self.shared.survey.revoke();
        if let Some(handle) = self.handle.take() {
            handle.thread().unpark();
            // A faulty synchronous driver must not indefinitely hold up shutdown.
            // If detached, its worker alone still owns and restores the device.
            let _ = self.closed.recv_timeout(survey::STOP_LIMIT);
            if handle.is_finished() {
                let _ = handle.join();
            }
        }
    }
}

#[cfg(windows)]
pub(super) fn enumerate() -> io::Result<Vec<(String, String)>> {
    #[cfg(not(test))]
    {
        native::enumerate()
    }
    #[cfg(test)]
    {
        Ok(Vec::new())
    }
}

#[cfg(windows)]
pub(super) fn direct(name: &str, identity: &str) -> io::Result<Box<dyn super::direct::Line>> {
    #[cfg(not(test))]
    {
        direct::open(name, identity, native::open)
    }
    #[cfg(test)]
    {
        let _ = (name, identity);
        Err(io::Error::other("ouverture COM désactivée pour les tests"))
    }
}

#[cfg(windows)]
impl Port {
    pub(super) fn selected(name: &str, identity: &str, input: bool) -> io::Result<Self> {
        if !valid_com(name) {
            return Err(io::Error::other("nom de port COM invalide"));
        }
        #[cfg(not(test))]
        {
            Self::start(native::open(name, input, Some(identity))?, input)
        }
        #[cfg(test)]
        {
            let _ = (identity, input);
            Err(io::Error::other("ouverture COM désactivée pour les tests"))
        }
    }
}

#[derive(Default)]
pub struct Port {
    worker: Option<Worker>,
    mapping: Option<Mapping>,
    generation: u64,
}

impl Port {
    #[cfg(windows)]
    pub fn from_args() -> io::Result<Self> {
        let Some((input, name)) = selection(std::env::args_os().skip(1))? else {
            return Ok(Self::default());
        };
        #[cfg(test)]
        {
            let _ = (input, name);
            Err(io::Error::other("ouverture COM désactivée pour les tests"))
        }
        #[cfg(not(test))]
        {
            Self::start(native::open(&name, input, None)?, input)
        }
    }

    fn start<A: Api>(api: A, input: bool) -> io::Result<Self> {
        Ok(Self {
            worker: Some(Worker::start(api, input)?),
            ..Self::default()
        })
    }

    pub(super) fn survey_handle(&self) -> Option<SurveyHandle> {
        let worker = self.worker.as_ref()?;
        if self.mapping.is_some() || !worker.shared.can_survey() || !worker.shared.survey.idle() {
            return None;
        }
        Some(SurveyHandle {
            shared: worker.shared.clone(),
            tx: worker.surveys.clone(),
            wake: worker.handle.as_ref()?.thread().clone(),
        })
    }

    fn status(&self) -> String {
        self.worker.as_ref().map_or_else(||
            "USB STATUS mode=NONE armed=false source=0 universe=0 fault=- sent=0 dropped=0 blocked=0 received=0 applied=0 ignored=0 invalid=0".into(),
            |worker|worker.shared.status(self.mapping))
    }

    pub(super) fn last(&self) -> Result<super::Transmission, &'static str> {
        let Some((0, universe)) = self.mapping else {
            return Err(super::NO_OUTPUT);
        };
        self.worker
            .as_ref()
            .ok_or(super::FAULT)?
            .shared
            .last(self.generation, universe)
    }

    pub fn off(&mut self) {
        self.mapping = None;
        if let Some(worker) = &self.worker {
            worker.shared.survey.revoke();
            worker.shared.desired.store(0, Ordering::Release);
            worker.wake();
        }
    }

    fn prepare(&self, engine: &Engine, words: &[&str]) -> Result<Mapping, String> {
        let worker = self
            .worker
            .as_ref()
            .filter(|w| w.shared.ready())
            .ok_or("port USB absent ou hors service")?;
        if self.mapping.is_some() {
            return Err("désarmer le port avec USB OFF".into());
        }
        match words {
            ["USB", "ARM", "OUT", universe] if !worker.shared.input => {
                let u = super::number(universe, 32768)?;
                if !engine.has_universe(u) {
                    return Err("univers sans appareil".into());
                }
                Ok((0, u))
            }
            ["USB", "ARM", "IN", source, universe] if worker.shared.input => {
                let src = super::number(source, 65535)?;
                let u = super::number(universe, 32768)?;
                if !engine.usb_bound(src, u) {
                    return Err("route USB absente".into());
                }
                Ok((src, u))
            }
            _ => Err("direction ou arguments USB incompatibles".into()),
        }
    }

    /// Immediate validation only. ARM/OFF finish on the worker after the
    /// generation barrier, without making the render loop wait for I/O.
    pub fn dispatch(
        &mut self,
        engine: &Engine,
        line: &str,
        done: impl FnOnce(Reply) + Send + 'static,
    ) {
        let words = line.split_whitespace().take(6).collect::<Vec<_>>();
        match words.as_slice() {
            ["USB"] | ["USB", "STATUS"] => done(Ok(self.status())),
            ["USB", "OFF"] => {
                self.off();
                if let Some(worker) = self.worker.as_ref().filter(|w| w.shared.ready()) {
                    worker.enqueue(Action::Off, done);
                } else {
                    done(Ok(self.status()))
                }
            }
            _ => {
                let mapping = match self.prepare(engine, &words) {
                    Ok(mapping) => mapping,
                    Err(e) => {
                        done(Err(e));
                        return;
                    }
                };
                let Some(worker) = &self.worker else {
                    done(Err("port USB absent".into()));
                    return;
                };
                let Some(epoch) = self.generation.checked_add(1) else {
                    done(Err("générations USB épuisées".into()));
                    return;
                };
                if !worker.shared.claim_arm(epoch) {
                    done(Err("recherche RDM en cours, attendre son arrêt".into()));
                    return;
                }
                self.generation = epoch;
                self.mapping = Some(mapping);
                worker.enqueue(Action::Arm(epoch, mapping), done);
            }
        }
    }

    pub fn capture(&mut self, engine: &mut Engine, ms: u64) {
        let Some((source, u)) = self.mapping else {
            return;
        };
        if source == 0 {
            return;
        }
        if !engine.usb_bound(source, u) {
            self.off();
            return;
        }
        let Some(worker) = &self.worker else { return };
        let port = &worker.shared;
        let Ok(mut queue) = port.incoming.try_lock() else {
            return;
        };
        let now = Instant::now();
        for _ in 0..QUEUE {
            let Some(frame) = queue.pop_front() else {
                break;
            };
            let age = now.saturating_duration_since(frame.at);
            if frame.epoch != self.generation || !port.enabled(frame.epoch) || age >= STALL {
                inc(&port.skipped, 1);
                continue;
            }
            let at = ms.saturating_sub(age.as_millis() as u64);
            if engine.receive_usb(source, u, &frame.data[..frame.len], at) > 0 {
                inc(&port.applied, 1)
            } else {
                inc(&port.ignored, 1)
            }
        }
    }

    pub fn submit(&mut self, frames: &BTreeMap<u16, [u8; 512]>, _ms: u64) {
        let Some((0, u)) = self.mapping else { return };
        let Some(data) = frames.get(&u) else {
            self.off();
            return;
        };
        let Some(worker) = &self.worker else { return };
        let port = &worker.shared;
        if !port.enabled(self.generation) {
            return;
        }
        let Ok(mut job) = port.outgoing.try_lock() else {
            inc(&port.skipped, 1);
            return;
        };
        let frame = Frame {
            epoch: self.generation,
            at: Instant::now(),
            len: data.len(),
            data: *data,
        };
        if job.replace(frame).is_some() {
            inc(&port.skipped, 1)
        }
        drop(job);
        worker.wake();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lanterne::{session::Session, usb_dmx::encode};

    #[test]
    fn selection_is_opt_in_and_never_accepts_file_unc_device_or_noncanonical_names() {
        let parse = |args: &[&str]| selection(args.iter().map(OsString::from));
        assert_eq!(parse(&[]).unwrap(), None);
        assert_eq!(parse(&["--local-session", "COM8"]).unwrap(), None);
        assert_eq!(
            parse(&["--dmx-pro-rx", "COM1"]).unwrap(),
            Some((true, "COM1".into()))
        );
        assert_eq!(
            parse(&["--dmx-pro-tx", "COM4096"]).unwrap(),
            Some((false, "COM4096".into()))
        );
        for n in 1..=MAX_COM {
            let name = format!("COM{n}");
            assert_eq!(
                parse(&["--dmx-pro-tx", &name]).unwrap(),
                Some((false, name))
            );
        }
        assert!(parse(&["--dmx-pro-rx"]).is_err());
        assert!(parse(&["--dmx-pro-rx", "COM1", "--dmx-pro-tx", "COM2"]).is_err());
        for bad in [
            "",
            "com1",
            "Com1",
            "COM",
            "COM0",
            "COM00",
            "COM01",
            "COM+1",
            "COM-1",
            "COM4097",
            "COM65536",
            "COM١",
            "COM¹",
            "COM２",
            "COM1:",
            "COM1.",
            "COM1 ",
            " COM1",
            "COM1\0",
            "COM1/",
            "LPT1",
            "CON",
            "NUL",
            "C:\\COM1",
            r"\\server\COM1",
            r"\\.\COM1",
            r"\\?\COM2",
            r"\\.\GLOBALROOT\Device\Serial0",
            r"\\.\pipe\COM1",
            "/dev/ttyUSB0",
            "../COM1",
        ] {
            assert!(parse(&["--dmx-pro-tx", bad]).is_err(), "{bad:?}");
        }
        for name in [r"\Device\VCP0", r"\Device\USBSER001", r"\Device\Serial12"] {
            let buf = format!("{name}\0\\Device\\OldMapping\0\0")
                .encode_utf16()
                .collect::<Vec<_>>();
            assert_eq!(local_target(&buf).unwrap(), name);
        }
        for name in [
            "",
            "C:\\path",
            "\\Device\\",
            r"\??\UNC\host\COM1",
            r"\Device\Mup\host\COM1",
            r"\Device\..",
            r"\Device\harddisk0\path",
        ] {
            let raw = name.encode_utf16().chain([0]).collect::<Vec<_>>();
            assert!(local_target(&raw).is_err(), "{name}");
        }
        assert!(local_target(&[0xd800, 0]).is_err());
        assert!(local_target(&r"\Device\VCP0".encode_utf16().collect::<Vec<_>>()).is_err());
    }

    mod last;
    mod rdm;

    type Gate = (mpsc::SyncSender<()>, mpsc::Receiver<()>);
    type Probe = Box<dyn FnMut(&mut Rig) + Send>;
    struct Rig {
        state: Dcb,
        times: Timeouts,
        calls: Vec<&'static str>,
        fail_at: Option<usize>,
        ignore_timeouts: bool,
        replaced: bool,
        unplugged: bool,
        corrupted: bool,
        chunks: VecDeque<Vec<u8>>,
        tx: Vec<u8>,
        fragment: usize,
        writes: usize,
        reads: usize,
        purge_rx: usize,
        purge_tx: usize,
        gate: Option<Gate>,
        verify_gate: Option<Gate>,
        probe: Option<Probe>,
    }
    fn original() -> Dcb {
        Dcb {
            length: 28,
            baud: 57600,
            flags: 0xBEEF_5FFF,
            width: 7,
            parity: 2,
            stop: 2,
            xon: 17,
            xoff: 19,
            xon_limit: 128,
            xoff_limit: 256,
            ..Dcb::default()
        }
    }
    fn prior_times() -> Timeouts {
        Timeouts {
            read_interval: 14,
            read_multiplier: 1,
            read_constant: 5,
            write_multiplier: 3,
            write_constant: 87,
        }
    }
    impl Default for Rig {
        fn default() -> Self {
            Self {
                state: original(),
                times: prior_times(),
                calls: Vec::new(),
                fail_at: None,
                ignore_timeouts: false,
                replaced: false,
                unplugged: false,
                corrupted: false,
                chunks: VecDeque::new(),
                tx: Vec::new(),
                fragment: usize::MAX,
                reads: 0,
                writes: 0,
                purge_rx: 0,
                purge_tx: 0,
                gate: None,
                verify_gate: None,
                probe: None,
            }
        }
    }
    impl Rig {
        fn record(&mut self, op: &'static str) -> io::Result<()> {
            self.calls.push(op);
            if self.fail_at == Some(self.calls.len()) {
                Err(io::Error::other(op))
            } else {
                Ok(())
            }
        }
    }
    #[derive(Default, Clone)]
    struct Mock(Arc<Mutex<Rig>>);
    impl Mock {
        fn lock(&self) -> std::sync::MutexGuard<'_, Rig> {
            self.0.lock().unwrap()
        }
        fn gate(&self) -> (mpsc::Receiver<()>, mpsc::SyncSender<()>) {
            let (ready, entered) = mpsc::sync_channel(1);
            let (done, wait) = mpsc::sync_channel(1);
            self.lock().gate = Some((ready, wait));
            (entered, done)
        }
        fn verify_restored(&self) {
            let rig = self.lock();
            assert_eq!(rig.state, original());
            assert_eq!(rig.times, prior_times());
        }
    }
    impl Api for Mock {
        fn state(&self) -> io::Result<Dcb> {
            let mut rig = self.lock();
            rig.record("state")?;
            Ok(rig.state)
        }
        fn timeouts(&self) -> io::Result<Timeouts> {
            let mut rig = self.lock();
            rig.record("timeouts")?;
            Ok(rig.times)
        }
        fn set_state(&mut self, cfg: &Dcb) -> io::Result<()> {
            let mut rig = self.lock();
            rig.state = *cfg;
            rig.record("set_state")
        }
        fn set_timeouts(&mut self, cfg: &Timeouts) -> io::Result<()> {
            let mut rig = self.lock();
            if !rig.ignore_timeouts {
                rig.times = *cfg;
            }
            rig.record("set_timeouts")
        }
        fn verify(&self) -> io::Result<()> {
            let mut rig = self.lock();
            if rig.reads > 0 {
                if let Some((ready, wait)) = rig.verify_gate.take() {
                    drop(rig);
                    ready.send(()).unwrap();
                    wait.recv_timeout(Duration::from_secs(3)).unwrap();
                    rig = self.lock();
                }
            }
            if rig.replaced {
                return Err(io::Error::other("identity changed"));
            }
            rig.record("verify")
        }
        fn purge(&mut self, input: bool) -> io::Result<()> {
            let gate = self.lock().gate.take();
            if let Some((ready, wait)) = gate {
                ready.send(()).unwrap();
                wait.recv_timeout(Duration::from_secs(3)).unwrap();
            }
            let mut rig = self.lock();
            if input {
                rig.purge_rx += 1;
                rig.chunks.clear()
            } else {
                rig.purge_tx += 1
            }
            rig.record("purge")
        }
        fn check(&mut self) -> io::Result<()> {
            let rig = self.lock();
            if rig.unplugged || rig.corrupted {
                return Err(io::Error::other("port failure"));
            }
            Ok(())
        }
    }
    impl Read for Mock {
        fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
            let mut rig = self.lock();
            rig.reads += 1;
            if rig.unplugged {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            let Some(mut chunk) = rig.chunks.pop_front() else {
                return Ok(0);
            };
            let n = chunk.len().min(out.len());
            out[..n].copy_from_slice(&chunk[..n]);
            if chunk.len() > n {
                chunk.drain(..n);
                rig.chunks.push_front(chunk);
            }
            Ok(n)
        }
    }
    impl Write for Mock {
        fn write(&mut self, data: &[u8]) -> io::Result<usize> {
            let mut rig = self.lock();
            if rig.unplugged {
                return Err(io::ErrorKind::BrokenPipe.into());
            }
            let n = data.len().min(rig.fragment);
            rig.tx.extend_from_slice(&data[..n]);
            rig.writes += 1;
            if let Some(mut probe) = rig.probe.take() {
                probe(&mut rig);
                rig.probe = Some(probe);
            }
            Ok(n)
        }
        fn flush(&mut self) -> io::Result<()> {
            panic!("no unbounded system flush")
        }
    }

    #[test]
    fn binary_preserves_baud_reserved_fields_and_static_pins_without_handshake() {
        let mut dcb = original();
        for pins in 0..=15u32 {
            let dtr = pins & 3;
            let rts = pins >> 2;
            dcb.flags = (original().flags & !0x3030) | (dtr << 4) | (rts << 12);
            let applied = dcb.binary().unwrap();
            assert_eq!(applied.baud, dcb.baud);
            assert_eq!(applied.flags & !0x7FFF, dcb.flags & !0x7FFF);
            assert_eq!(
                applied.flags & 0x7FFF,
                1 | (((dtr == 1) as u32) << 4) | (((rts == 1) as u32) << 12)
            );
            assert_eq!((applied.width, applied.parity, applied.stop), (8, 0, 0));
        }
        dcb.xoff = dcb.xon;
        assert!(dcb.binary().is_err());
        let mut bad = original();
        bad.length = 27;
        assert!(bad.binary().is_err());
    }

    #[test]
    fn settings_are_verified_and_rolled_back_on_all_eight_setup_failures() {
        let mock = Mock::default();
        let mut device = Device::new(mock.clone(), true).unwrap();
        {
            let rig = mock.lock();
            assert_eq!(rig.state, original().binary().unwrap());
            assert_eq!(rig.times, TIMEOUTS);
            assert_eq!(rig.times.read_interval, u32::MAX);
            assert_eq!(rig.times.write_constant, 20);
            assert_eq!(
                rig.calls,
                [
                    "verify",
                    "state",
                    "timeouts",
                    "set_state",
                    "set_timeouts",
                    "state",
                    "timeouts",
                    "verify"
                ]
            );
            assert_eq!(
                (rig.reads, rig.writes, rig.purge_rx, rig.purge_tx),
                (0, 0, 0, 0)
            );
        }
        assert_eq!(
            device.read(&mut [0; 32]).unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        assert_eq!(
            device.write(&[10]).unwrap_err().kind(),
            io::ErrorKind::PermissionDenied
        );
        drop(device);
        mock.verify_restored();
        for step in 1..=8 {
            let mock = Mock::default();
            mock.lock().fail_at = Some(step);
            assert!(Device::new(mock.clone(), false).is_err(), "step {step}");
            mock.verify_restored();
            assert!(mock.lock().tx.is_empty());
        }
        let mock = Mock::default();
        mock.lock().ignore_timeouts = true;
        assert!(Device::new(mock.clone(), false).is_err());
        mock.verify_restored();
    }

    #[test]
    fn failed_timeout_restore_does_not_skip_dcb_restore_and_does_not_retry() {
        let mock = Mock::default();
        let mut device = Device::new(mock.clone(), false).unwrap();
        mock.lock().fail_at = Some(9);
        assert!(device.restore().is_err());
        mock.verify_restored();
        assert_eq!(&mock.lock().calls[8..], &["set_timeouts", "set_state"]);
        drop(device);
        assert_eq!(mock.lock().calls.len(), 10);
    }

    fn call(port: &mut Port, engine: &Engine, line: &str) -> Reply {
        let (tx, rx) = mpsc::sync_channel(2);
        port.dispatch(engine, line, move |result| tx.send(result).unwrap());
        let answer = rx.recv_timeout(Duration::from_secs(2)).unwrap();
        assert!(rx.try_recv().is_err());
        answer
    }

    fn until(mut done: impl FnMut() -> bool) {
        let limit = Instant::now() + Duration::from_secs(2);
        while !done() {
            assert!(Instant::now() < limit, "worker did not respond");
            thread::yield_now()
        }
    }

    fn show() -> Session {
        let mut show = Session::default();
        for cmd in ["PATCH 1 1 1 DIM16", "ROUTE 1 DIM USB 4 8 511 130 HOLD 250"] {
            show.execute(cmd, 0).unwrap();
        }
        show
    }

    fn input(slots: &[u8], status: u8) -> Vec<u8> {
        let mut bytes = vec![0x7e, 5];
        bytes.extend_from_slice(&(slots.len() as u16 + 2).to_le_bytes());
        bytes.extend_from_slice(&[status, 0]);
        bytes.extend_from_slice(slots);
        bytes.push(0xe7);
        bytes
    }

    #[test]
    fn invalid_routes_and_changed_selection_never_arm_or_emit() {
        let mut none = Port::default();
        let show = show();
        let e = &show.engine;
        assert!(call(&mut none, e, "USB STATUS")
            .unwrap()
            .contains("mode=NONE armed=false"));
        assert!(call(&mut none, e, "USB ARM OUT 1").is_err());
        let mock = Mock::default();
        let mut p = Port::start(mock.clone(), true).unwrap();
        for bad in [
            "USB ARM OUT 1",
            "USB ARM IN 4 9",
            "USB ARM IN 0 8",
            "USB ARM IN 4 0",
            "USB ARM IN 4 32769",
            "USB ARM IN 4 8 1",
            "USB ARM IN 65536 8",
        ] {
            assert!(call(&mut p, e, bad).is_err(), "{bad}");
        }
        assert_eq!(mock.lock().purge_rx, 0);
        mock.lock().replaced = true;
        assert!(call(&mut p, e, "USB ARM IN 4 8").is_err());
        let status = call(&mut p, e, "USB").unwrap();
        assert!(status.contains("armed=false") && status.contains("fault=READ"));
        mock.lock().replaced = false;
        assert!(call(&mut p, e, "USB ARM IN 4 8").is_err());
        drop(p);
        mock.verify_restored();
        assert_eq!(mock.lock().reads, 0);
        assert!(mock.lock().tx.is_empty());
    }

    #[test]
    fn input_arm_purges_old_data_handles_fragmentation_and_invalidates_removed_route() {
        let mock = Mock::default();
        let mut p = Port::start(mock.clone(), true).unwrap();
        let mut show = show();
        let engine = &mut show.engine;
        let mut slots = [0; 512];
        slots[510..].copy_from_slice(&[0x7E, 0xE7]);
        let packet = input(&slots, 0);
        mock.lock().chunks.push_back(packet.clone());
        assert!(call(&mut p, engine, "USB ARM IN 4 8")
            .unwrap()
            .contains("armed=true source=4 universe=8"));
        assert!(mock.lock().chunks.is_empty());
        assert!(call(&mut p, engine, "USB ARM IN 4 8").is_err());
        let shared = p.worker.as_ref().unwrap().shared.clone();
        {
            let mut rig = mock.lock();
            rig.chunks.push_back(input(&slots[..511], 0));
            rig.chunks.push_back(input(&slots, 1));
            rig.chunks.extend(packet.chunks(5).map(<[u8]>::to_vec));
        }
        // Poll while fragments arrive, like the renderer. Holding the first
        // frame until the last fragment is processed can make it genuinely
        // stale on a busy host even though the driver delivered it in time.
        until(|| {
            p.capture(engine, 100);
            read_count(&shared.received) == 2 && read_count(&shared.applied) == 1
        });
        assert_eq!(read_count(&shared.applied), 1);
        assert_eq!(read_count(&shared.ignored), 1);
        assert_eq!(read_count(&shared.invalid), 1);
        assert_eq!(&engine.frames(100)[&1][..2], &[0x7E, 0xE7]);
        engine.apply("UNROUTE 1 DIM USB 4", 101).unwrap();
        p.capture(engine, 101);
        assert!(call(&mut p, engine, "USB").unwrap().contains("armed=false"));
        until(|| mock.lock().purge_rx >= 2);
        assert!(mock.lock().tx.is_empty());
        drop(p);
        mock.verify_restored();
    }

    #[test]
    fn expired_input_is_dropped_and_render_never_waits_for_the_inbox() {
        let mock = Mock::default();
        let mut p = Port::start(mock, true).unwrap();
        let mut show = show();
        call(&mut p, &show.engine, "USB ARM IN 4 8").unwrap();
        let shared = p.worker.as_ref().unwrap().shared.clone();
        let old = Instant::now() - STALL;
        shared.accept(1, &[255; 512], old);
        let locked = shared.incoming.lock().unwrap();
        p.capture(&mut show.engine, 100);
        assert_eq!(locked.len(), 1);
        drop(locked);
        p.capture(&mut show.engine, 100);
        assert_eq!(read_count(&shared.skipped), 1);
        assert_eq!(read_count(&shared.applied), 0);
        assert_eq!(read_count(&shared.ignored), 0);
        for _ in 0..QUEUE + 5 {
            shared.accept(1, &[20; 512], old)
        }
        assert_eq!(shared.incoming.lock().unwrap().len(), QUEUE);
        assert_eq!(read_count(&shared.skipped), 6);
        p.capture(&mut show.engine, 200);
        assert_eq!(read_count(&shared.skipped), QUEUE as u64 + 6);
        assert_eq!(read_count(&shared.applied), 0);
        assert!(shared.enabled(1));
    }

    #[test]
    fn disconnected_fragment_cannot_release_its_embedded_frame() {
        let mock = Mock::default();
        let mut p = Port::start(mock.clone(), true).unwrap();
        let mut show = show();
        call(&mut p, &show.engine, "USB ARM IN 4 8").unwrap();
        let mut fragment = vec![0x7e, 5, 0x58, 2]; // valid declared length 600
        fragment.extend_from_slice(&input(&[240; 512], 0));
        let before = {
            let mut rig = mock.lock();
            rig.chunks.push_back(fragment);
            rig.reads
        };
        // Wait for the next read. An empty driver queue alone does not prove
        // that the post-read status check and decoder consumed the fragment.
        until(|| mock.lock().reads >= before + 2);
        mock.lock().unplugged = true;
        let shared = p.worker.as_ref().unwrap().shared.clone();
        until(|| shared.fault.load(Ordering::Acquire) == READ);
        p.capture(&mut show.engine, 40);
        assert_eq!(read_count(&shared.applied), 0);
        assert_eq!(read_count(&shared.received), 0);
        assert!(call(&mut p, &show.engine, "USB ARM IN 4 8").is_err());
        drop(p);
        mock.verify_restored();
        assert_eq!(read_count(&shared.invalid), 1);
    }

    fn active_driver(mock: Mock) -> Driver<Mock> {
        let shared = Arc::new(Shared::new(false));
        let mut driver = Driver::new(Device::new(mock, false).unwrap(), shared.clone());
        shared.desired.store(1, Ordering::Release);
        driver.command(Order {
            action: Action::Arm(1, (0, 1)),
            ack: Ack(Some(Box::new(|r| {
                assert!(r.unwrap().contains("armed=true"));
            }))),
        });
        driver
    }

    fn post(driver: &Driver<Mock>, at: Instant, epoch: u64, value: u8) {
        *driver.shared.outgoing.lock().unwrap() = Some(Frame {
            epoch,
            at,
            len: 512,
            data: [value; 512],
        });
    }

    #[test]
    fn output_short_writes_complete_in_order_and_do_not_replay_old_generation() {
        let mock = Mock::default();
        mock.lock().fragment = 7;
        let mut driver = active_driver(mock.clone());
        let now = Instant::now() + Duration::from_secs(1);
        post(&driver, now, 0, 111);
        driver.output(now);
        post(&driver, now - STALL, 1, 222);
        driver.output(now);
        assert_eq!(read_count(&driver.shared.skipped), 2);
        assert!(mock.lock().tx.is_empty());
        post(&driver, now, 1, 0x7e);
        driver.output(now);
        assert_eq!(mock.lock().tx.len(), 28);
        post(&driver, now, 1, 12);
        driver.output(now);
        post(&driver, now, 1, 0xe7);
        for _ in 0..40 {
            driver.output(now)
        }
        let mut expected = encode(&[0x7e; 512]).to_vec();
        expected.extend_from_slice(&encode(&[0xe7; 512]));
        assert_eq!(mock.lock().tx, expected);
        assert_eq!(read_count(&driver.shared.sent), 2);
        assert_eq!(read_count(&driver.shared.dropped), 1);
        let frame = driver.shared.last(1, 1).unwrap();
        assert_eq!(frame.sent, 2);
        assert_eq!(frame.packet, expected[PACKET_BYTES..]);
        driver.shared.desired.store(0, Ordering::Release);
        driver.step();
        assert_eq!(driver.shared.fault.load(Ordering::Acquire), HEALTHY);
        assert_eq!(driver.writer.pending(), 0);
        assert_eq!(mock.lock().purge_tx, 2);
    }

    #[test]
    fn off_at_every_byte_boundary_only_invalidates_an_incomplete_prefix() {
        for n in 0..=PACKET_BYTES {
            let mock = Mock::default();
            mock.lock().fragment = n;
            let mut driver = active_driver(mock.clone());
            driver.writer.queue(&[99; 512]);
            assert!(!driver.writer.pump(&mut driver.device).unwrap());
            assert!(driver.writer.completed().is_none());
            driver.writer.queue(&[22; 512]);
            driver.shared.desired.store(0, Ordering::Release);
            driver.retire();
            let complete = n == PACKET_BYTES;
            let partial = n != 0 && !complete;
            assert_eq!(
                driver.shared.fault.load(Ordering::Acquire),
                if partial { INTERRUPTED } else { HEALTHY },
                "boundary {n}"
            );
            assert_eq!(read_count(&driver.shared.sent), u64::from(complete));
            assert!(driver.shared.last(1, 1).is_err());
            assert!(driver.writer.completed().is_none());
            assert_eq!(driver.writer.pending(), 0);
            assert_eq!(mock.lock().tx, encode(&[99; 512])[..n]);
            assert_eq!(mock.lock().writes, 1);
            if !partial {
                driver.shared.desired.store(2, Ordering::Release);
                driver.command(Order {
                    action: Action::Arm(2, (0, 1)),
                    ack: Ack(Some(Box::new(|r| {
                        r.unwrap();
                    }))),
                });
                driver.step();
                assert_eq!(mock.lock().writes, 1);
                assert!(driver.shared.enabled(2));
                assert_eq!(
                    driver.shared.last(2, 1).err(),
                    Some(crate::serial::NO_FRAME)
                );
            }
        }
    }

    #[test]
    fn output_stall_is_terminal_at_exactly_one_hundred_ms() {
        let mock = Mock::default();
        mock.lock().fragment = 0;
        let mut driver = active_driver(mock.clone());
        let now = Instant::now() + Duration::from_secs(1);
        post(&driver, now, 1, 255);
        driver.output(now);
        driver.output(now + STALL - Duration::from_millis(1));
        assert!(driver.shared.enabled(1));
        assert_eq!(read_count(&driver.shared.blocked), 2);
        driver.output(now + STALL);
        assert_eq!(driver.shared.fault.load(Ordering::Acquire), BLOCKED);
        mock.lock().fragment = usize::MAX;
        driver.step();
        assert!(mock.lock().tx.is_empty());
        assert!(driver.shared.status(None).contains("fault=STALL"));
    }

    #[test]
    fn partial_output_is_never_completed_after_off_or_disconnection() {
        for loss in [false, true] {
            let mock = Mock::default();
            mock.lock().fragment = 1;
            let mut driver = active_driver(mock.clone());
            let now = Instant::now();
            post(&driver, now, 1, 40);
            driver.output(now);
            assert_eq!(mock.lock().tx.len(), 4);
            if loss {
                mock.lock().unplugged = true;
                driver.output(now)
            }
            driver.shared.desired.store(0, Ordering::Release);
            driver.step();
            assert_eq!(
                driver.shared.fault.load(Ordering::Acquire),
                if loss { WRITE } else { INTERRUPTED }
            );
            assert_eq!(driver.writer.pending(), 0);
            mock.lock().unplugged = false;
            driver.shared.desired.store(2, Ordering::Release);
            driver.command(Order {
                action: Action::Arm(2, (0, 1)),
                ack: Ack(Some(Box::new(|r| assert!(r.is_err())))),
            });
            post(&driver, now, 2, 255);
            driver.step();
            assert_eq!(mock.lock().tx.len(), 4);
            drop(driver);
            mock.verify_restored();
        }
    }

    #[test]
    fn asynchronous_arm_and_off_do_not_block_render_when_driver_pauses() {
        let mock = Mock::default();
        let (entered, release) = mock.gate();
        let mut p = Port::start(mock.clone(), false).unwrap();
        let show = show();
        let e = &show.engine;
        let (armed, answer) = mpsc::sync_channel(2);
        p.dispatch(e, "USB ARM OUT 1", move |result| {
            armed.send(result).unwrap()
        });
        entered.recv_timeout(Duration::from_secs(1)).unwrap();
        assert!(answer.try_recv().is_err());
        assert!(call(&mut p, e, "USB STATUS")
            .unwrap()
            .contains("armed=false"));
        p.submit(&e.frames(0), 0);
        let (off, closed) = mpsc::sync_channel(2);
        p.dispatch(e, "USB OFF", move |result| off.send(result).unwrap());
        assert!(closed.try_recv().is_err());
        release.send(()).unwrap();
        assert!(answer
            .recv_timeout(Duration::from_secs(1))
            .unwrap()
            .is_err());
        assert!(closed
            .recv_timeout(Duration::from_secs(1))
            .unwrap()
            .unwrap()
            .contains("armed=false"));
        assert!(mock.lock().tx.is_empty());
        assert!(call(&mut p, e, "USB ARM OUT 1")
            .unwrap()
            .contains("armed=true"));
        let shared = p.worker.as_ref().unwrap().shared.clone();
        let lock = shared.outgoing.lock().unwrap();
        p.submit(&e.frames(1), 1);
        assert_eq!(read_count(&shared.skipped), 1);
        drop(lock);
        until(|| {
            let before = read_count(&shared.skipped);
            p.submit(&e.frames(2), 2);
            read_count(&shared.skipped) == before
        });
        until(|| read_count(&shared.sent) == 1);
        p.submit(&BTreeMap::new(), 3);
        assert!(call(&mut p, e, "USB").unwrap().contains("armed=false"));
        drop(p);
        assert_eq!(mock.lock().tx.len(), 518);
        mock.verify_restored();
    }

    #[test]
    fn destruction_answers_in_flight_and_queued_callbacks_exactly_once() {
        let mock = Mock::default();
        let (entered, release) = mock.gate();
        let mut p = Port::start(mock.clone(), false).unwrap();
        let shared = p.worker.as_ref().unwrap().shared.clone();
        let show = show();
        let (sender, answers) = mpsc::sync_channel(4);
        for (id, cmd) in [(1, "USB ARM OUT 1"), (2, "USB OFF")] {
            let tx = sender.clone();
            p.dispatch(&show.engine, cmd, move |result| {
                tx.send((id, result)).unwrap()
            });
            if id == 1 {
                entered.recv_timeout(Duration::from_secs(1)).unwrap()
            }
        }
        drop(sender);
        let close = thread::spawn(move || drop(p));
        until(|| shared.stop.load(Ordering::Acquire));
        release.send(()).unwrap();
        close.join().unwrap();
        let mut ids = Vec::new();
        for _ in 0..2 {
            let (id, result) = answers.recv_timeout(Duration::from_secs(1)).unwrap();
            assert!(result.is_err());
            ids.push(id);
        }
        ids.sort_unstable();
        assert_eq!(ids, [1, 2]);
        assert_eq!(answers.try_recv(), Err(mpsc::TryRecvError::Disconnected));
        assert!(mock.lock().tx.is_empty());
        mock.verify_restored();
    }

    // A test-only fixture for tests/serial_windows.py. Two in-memory devices
    // exercise the actual driver. No CLI, file path or native API is reachable.
    #[test]
    fn independent_packets() {
        use std::fmt::Write as _;
        let foreign = std::env::var("LANTERNE_TEST_COM_PACKETS").ok();
        let bytes = if let Some(text) = &foreign {
            assert!(
                text.len() <= 16384
                    && text.len() % 2 == 0
                    && text.bytes().all(|b| b.is_ascii_hexdigit())
            );
            (0..text.len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&text[i..i + 2], 16).unwrap())
                .collect()
        } else {
            input(&[0x7e; 512], 0)
        };
        let rx = Mock::default();
        let shared = Arc::new(Shared::new(true));
        let mut source = Driver::new(Device::new(rx.clone(), true).unwrap(), shared.clone());
        shared.desired.store(1, Ordering::Release);
        source.command(Order {
            action: Action::Arm(1, (4, 8)),
            ack: Ack(Some(Box::new(|r| {
                r.unwrap();
            }))),
        });
        rx.lock()
            .chunks
            .extend(bytes.chunks(13).map(<[u8]>::to_vec));
        while !rx.lock().chunks.is_empty() {
            source.input()
        }
        let tx = Mock::default();
        tx.lock().fragment = 5;
        let mut output = active_driver(tx.clone());
        let at = Instant::now() + Duration::from_secs(1);
        let mut lengths = Vec::new();
        while let Some(mut frame) = shared.incoming.lock().unwrap().pop_front() {
            lengths.push(frame.len.to_string());
            frame.at = at;
            *output.shared.outgoing.lock().unwrap() = Some(frame);
            for _ in 0..32 {
                output.output(at)
            }
            assert_eq!(output.writer.pending(), 0);
        }
        let sent = read_count(&output.shared.sent);
        assert_eq!(sent, lengths.len() as u64);
        assert_eq!(sent, read_count(&shared.received));
        let data = &tx.lock().tx;
        if foreign.is_some() {
            let mut hex = String::with_capacity(data.len() * 2);
            for b in data {
                write!(hex, "{b:02X}").unwrap();
            }
            println!(
                "COM-MOCK {} {} {}",
                lengths.join(","),
                read_count(&shared.invalid),
                hex
            );
        } else {
            assert_eq!(data.as_slice(), encode(&[0x7e; 512]));
        }
    }
}
