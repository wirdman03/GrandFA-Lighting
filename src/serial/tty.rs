//! Reversible binary profiles for already-open USB Pro and Open DMX terminals.
//! The owner installs and drops this guard outside the rendering loop.
use std::{
    collections::BTreeSet,
    ffi::{c_int, c_ulong},
    fs::File,
    io,
    os::{
        fd::AsRawFd,
        unix::fs::{FileTypeExt, MetadataExt},
    },
    sync::Mutex,
};

mod direct;

pub(super) fn direct(file: File) -> io::Result<Box<dyn super::direct::Line>> {
    direct::open(file)
}

const LOCK_EX: c_int = 2;
const LOCK_NB: c_int = 4;
const LOCK_UN: c_int = 8;

extern "C" {
    fn flock(fd: c_int, op: c_int) -> c_int;
    fn ioctl(fd: c_int, request: c_ulong, ...) -> c_int;
    #[cfg(target_os = "macos")]
    fn tcgetattr(fd: c_int, settings: *mut Settings) -> c_int;
    #[cfg(target_os = "macos")]
    fn tcsetattr(fd: c_int, when: c_int, settings: *const Settings) -> c_int;
}

// Darwin LP64 sys/termios.h. Baud rates are separate from c_cflag.
#[cfg(target_os = "macos")]
mod abi {
    pub(super) type Word = u64;
    pub(super) const NCCS: usize = 20;
    pub(super) const VMIN: usize = 16;
    pub(super) const VTIME: usize = 17;
    // CIGNORE, CSIZE, CSTOPB, PARENB, PARODD, all five modem flow flags.
    pub(super) const CLEAR: Word = 1 | 0x300 | 0x400 | 0x1000 | 0x2000 | 0x1f0000;
    pub(super) const ENABLE: Word = 0x300 | 0x800 | 0x8000; // CS8, CREAD, CLOCAL
    pub(super) const ICANON: Word = 0x100;
    pub(super) const PENDIN: Word = 0x20000000;
    pub(super) const TIOCGETD: Word = 0x4004741a;
    // IXON, IXOFF. IXANY alone is inert.
    pub(super) const SOFTWARE_FLOW: Word = 0x200 | 0x400;
    // ECHO, ECHONL, ISIG, ICANON, IEXTEN, EXTPROC, FLUSHO.
    pub(super) const PROCESS: Word = 0x8 | 0x10 | 0x80 | ICANON | 0x400 | 0x800 | 0x800000;
    pub(super) const FIONREAD: Word = 0x4004667f;
}

// Linux x86_64 and arm64 use asm-generic termios2. In particular, use
// the kernel's 19 cc bytes, not glibc termios with 32. Keep BOTHER speeds.
#[cfg(target_os = "linux")]
mod abi {
    pub(super) type Word = u32;
    pub(super) const NCCS: usize = 19;
    pub(super) const VMIN: usize = 6;
    pub(super) const VTIME: usize = 5;
    // CSIZE, CSTOPB, PARENB, PARODD, CMSPAR, CRTSCTS.
    pub(super) const CLEAR: Word = 0x30 | 0x40 | 0x100 | 0x200 | 0xc0000000;
    pub(super) const ENABLE: Word = 0x30 | 0x80 | 0x800; // CS8, CREAD, CLOCAL
    pub(super) const CBAUD: Word = 0x100f;
    // IUCLC, IXON, IXOFF.
    pub(super) const SOFTWARE_FLOW: Word = 0x200 | 0x400 | 0x1000;
    // ISIG, ICANON, ECHO, ECHONL, FLUSHO, IEXTEN, EXTPROC.
    pub(super) const PROCESS: Word = 1 | 2 | 8 | 0x40 | 0x1000 | 0x8000 | 0x10000;
    pub(super) const TCGETS2: super::c_ulong = 0x802c542a;
    pub(super) const TCSETS2: super::c_ulong = 0x402c542b;
}

use abi::*;

#[repr(C)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
struct Settings {
    input: Word,
    output: Word,
    control: Word,
    local: Word,
    #[cfg(target_os = "linux")]
    line: u8,
    cc: [u8; NCCS],
    ispeed: Word,
    ospeed: Word,
}

const _: () = {
    use std::mem::{offset_of, size_of};
    #[cfg(target_os = "macos")]
    assert!(
        size_of::<Settings>() == 72
            && offset_of!(Settings, cc) == 32
            && offset_of!(Settings, ispeed) == 56
    );
    #[cfg(target_os = "linux")]
    assert!(
        size_of::<Settings>() == 44
            && offset_of!(Settings, cc) == 17
            && offset_of!(Settings, ispeed) == 36
    );
};

fn checked(mut call: impl FnMut() -> c_int) -> io::Result<()> {
    loop {
        if call() != -1 {
            return Ok(());
        }
        let err = io::Error::last_os_error();
        if err.kind() != io::ErrorKind::Interrupted {
            return Err(err);
        }
    }
}

fn lock(file: &File, op: c_int) -> io::Result<()> {
    // SAFETY: the caller owns a live descriptor for the entire call.
    checked(|| unsafe { flock(file.as_raw_fd(), op) })
}

#[cfg(target_os = "macos")]
fn integer(file: &File, request: c_ulong) -> io::Result<c_int> {
    let mut value: c_int = 0;
    // SAFETY: both supported requests have one int output parameter.
    debug_assert!(matches!(request, TIOCGETD | FIONREAD));
    checked(|| unsafe { ioctl(file.as_raw_fd(), request, &raw mut value) })?;
    Ok(value)
}

impl Settings {
    fn read(file: &File) -> io::Result<Self> {
        let mut value = Self::default();
        // SAFETY: the matching ABI and size are checked above. The writable
        // buffer outlives the system call, including any interrupted attempt.
        #[cfg(target_os = "macos")]
        checked(|| unsafe { tcgetattr(file.as_raw_fd(), &mut value) })?;
        #[cfg(target_os = "linux")]
        checked(|| unsafe { ioctl(file.as_raw_fd(), TCGETS2, &raw mut value) })?;
        Ok(value)
    }

    fn apply(&self, file: &File) -> io::Result<()> {
        // SAFETY: the live input object has the exact target layout. Both
        // operations are immediate, without draining or flushing a queue.
        #[cfg(target_os = "macos")]
        return checked(|| unsafe { tcsetattr(file.as_raw_fd(), 0, self) }); // TCSANOW
        #[cfg(target_os = "linux")]
        return checked(|| unsafe { ioctl(file.as_raw_fd(), TCSETS2, self as *const Self) });
    }

    fn binary(mut self) -> io::Result<Self> {
        #[cfg(target_os = "linux")]
        if self.line != 0 || self.control & CBAUD == 0 {
            return Err(io::Error::other("discipline ou débit série incompatible"));
        }
        if self.ospeed == 0 {
            return Err(io::Error::other("débit de sortie série nul"));
        }
        self.input = 0;
        self.output = 0;
        self.local = 0;
        self.control = (self.control & !CLEAR) | ENABLE;
        self.cc[VMIN] = 1;
        self.cc[VTIME] = 0;
        Ok(self)
    }

    fn restore(&self, file: &File) -> io::Result<()> {
        // Darwin raises PENDIN on re-entering canonical mode. Let the
        // kernel settle that transient bit only if no input was waiting.
        #[cfg(target_os = "macos")]
        let empty =
            self.local & (ICANON | PENDIN) == ICANON && integer(file, FIONREAD).ok() == Some(0);
        self.apply(file)?;
        #[cfg(target_os = "macos")]
        if empty {
            integer(file, FIONREAD)?;
        }
        Ok(())
    }
}

// flock is released automatically with the last reference to this
// open file description. No change to termios on the direct CLI path.
pub(super) fn claim(file: &File) -> io::Result<()> {
    lock(file, LOCK_EX | LOCK_NB).map_err(|error| match error.kind() {
        io::ErrorKind::WouldBlock => io::Error::other("port USB occupé"),
        _ => error,
    })
}

// Preconfigured terminals may retain dormant ONLCR and echo flags.
// Do not impose a baud rate, change modem lines or configure the driver.
pub(super) fn require_binary(file: &File) -> io::Result<()> {
    #[cfg(target_os = "macos")]
    if integer(file, TIOCGETD)? != 0 {
        return Err(io::Error::other("discipline de terminal incompatible"));
    }
    let current = Settings::read(file)?;
    let wanted = current.binary()?;
    // BRKINT, PARMRK, INPCK, ISTRIP, INLCR, IGNCR, ICRNL.
    const INPUT: Word = 2 | 8 | 0x10 | 0x20 | 0x40 | 0x80 | 0x100;
    const OPOST: Word = 1;
    // CLOCAL is not required for an externally configured port.
    #[cfg(target_os = "macos")]
    const CLOCAL: Word = 0x8000;
    #[cfg(target_os = "linux")]
    const CLOCAL: Word = 0x800;
    if current.input & (INPUT | SOFTWARE_FLOW) != 0
        || current.output & OPOST != 0
        || current.local & PROCESS != 0
        || (current.control ^ wanted.control) & !CLOCAL != 0
        || current.cc[VMIN] != 1
        || current.cc[VTIME] != 0
    {
        return Err(io::Error::other(
            "mode binaire requis pour USB Pro, vérifier le port ou ouvrir depuis le pupitre avec USBLINK",
        ));
    }
    Ok(())
}

// flock alone cannot reject a second guard using a dup of the same open
// description. Keep the process lock only around the device set, never I/O.
static HELD: Mutex<BTreeSet<u64>> = Mutex::new(BTreeSet::new());

pub(crate) struct Guard {
    file: File,
    device: u64,
    locked: bool,
    original: Option<Settings>,
}

impl Guard {
    pub(crate) fn install(file: &File) -> io::Result<Self> {
        Self::install_checked(file, Settings::read)
    }

    fn install_checked(
        file: &File,
        readback: impl FnOnce(&File) -> io::Result<Settings>,
    ) -> io::Result<Self> {
        let mut guard = Self::acquire(file.try_clone()?)?;
        let before = Settings::read(&guard.file)?;
        let wanted = before.binary()?;
        if wanted != before {
            // Arm rollback before any attempted write, even a partial one.
            guard.original = Some(before);
            wanted.apply(&guard.file)?;
        }
        if readback(&guard.file)? != wanted {
            return Err(io::Error::other("mode série binaire non confirmé"));
        }
        Ok(guard)
    }

    fn acquire(file: File) -> io::Result<Self> {
        let meta = file.metadata()?;
        if !meta.file_type().is_char_device() {
            return Err(io::Error::other("périphérique série requis"));
        }
        let device = meta.rdev();
        if !HELD
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .insert(device)
        {
            return Err(io::Error::from(io::ErrorKind::WouldBlock));
        }
        let mut guard = Self {
            file,
            device,
            locked: false,
            original: None,
        };
        lock(&guard.file, LOCK_EX | LOCK_NB)?;
        guard.locked = true;
        #[cfg(target_os = "macos")]
        if integer(&guard.file, TIOCGETD)? != 0 {
            return Err(io::Error::other("discipline de terminal incompatible"));
        }
        Ok(guard)
    }
}

impl Drop for Guard {
    fn drop(&mut self) {
        if let Some(before) = self.original {
            let _ = before.restore(&self.file);
        }
        if self.locked {
            let _ = lock(&self.file, LOCK_UN);
        }
        HELD.lock()
            .unwrap_or_else(|e| e.into_inner())
            .remove(&self.device);
    }
}

#[cfg(test)]
pub(in crate::serial) mod tests {
    pub(crate) mod plug;
    use super::*;
    use std::{
        ffi::{c_char, c_void, OsStr},
        io::{Read, Write},
        os::{fd::FromRawFd, unix::ffi::OsStrExt},
        path::PathBuf,
        ptr,
        time::{Duration, Instant},
    };

    #[cfg_attr(target_os = "linux", link(name = "util"))]
    extern "C" {
        fn openpty(
            master: *mut c_int,
            slave: *mut c_int,
            name: *mut c_char,
            term: *const c_void,
            window: *const c_void,
        ) -> c_int;
        fn ttyname_r(fd: c_int, name: *mut c_char, length: usize) -> c_int;
        fn fcntl(fd: c_int, op: c_int, ...) -> c_int;
    }

    #[cfg(target_os = "macos")]
    const NONBLOCK: c_int = 4;
    #[cfg(target_os = "linux")]
    const NONBLOCK: c_int = 0x800;

    fn flags(file: &File) -> c_int {
        // SAFETY: F_GETFL requires only a live file descriptor.
        let result = unsafe { fcntl(file.as_raw_fd(), 3) };
        assert!(result >= 0);
        result
    }

    struct Pair {
        master: File,
        slave: File,
        path: PathBuf,
    }

    impl Pair {
        fn new() -> Self {
            let (mut master, mut slave) = (-1, -1);
            // SAFETY: openpty writes two new descriptors. No external name
            // or optional settings. The returned descriptors are owned once.
            let rc = unsafe {
                openpty(
                    &mut master,
                    &mut slave,
                    ptr::null_mut(),
                    ptr::null(),
                    ptr::null(),
                )
            };
            assert_eq!(rc, 0, "openpty: {}", io::Error::last_os_error());
            let (master, slave) = unsafe { (File::from_raw_fd(master), File::from_raw_fd(slave)) };
            let mut name = [0_u8; 1024];
            // SAFETY: the writable name buffer has the stated length. The
            // test never takes a terminal name from an argument or the host.
            let rc = unsafe { ttyname_r(slave.as_raw_fd(), name.as_mut_ptr().cast(), name.len()) };
            assert_eq!(rc, 0);
            let end = name.iter().position(|&byte| byte == 0).unwrap();
            let path = PathBuf::from(OsStr::from_bytes(&name[..end]));
            // SAFETY: F_SETFL takes one int. Change only this test's master.
            checked(|| unsafe { fcntl(master.as_raw_fd(), 4, flags(&master) | NONBLOCK) }).unwrap();
            Self {
                master,
                slave,
                path,
            }
        }

        fn open(&self, input: bool) -> File {
            let file = super::super::terminal(&self.path, input).unwrap();
            assert_eq!(
                file.metadata().unwrap().rdev(),
                self.slave.metadata().unwrap().rdev()
            );
            assert_ne!(flags(&file) & NONBLOCK, 0);
            file
        }
    }

    pub(super) fn direct_pair(input: bool) -> (File, File, File) {
        let pair = Pair::new();
        let file = pair.open(input);
        (pair.master, pair.slave, file)
    }

    pub(super) fn receive(mut file: &File, expected: &[u8]) {
        let mut buf = [0; 1024];
        let mut got = 0;
        let until = Instant::now() + Duration::from_secs(2);
        while got < expected.len() {
            assert!(Instant::now() < until, "received {got}/{}", expected.len());
            match file.read(&mut buf[got..]) {
                Ok(0) => panic!("unexpected EOF"),
                Ok(n) => got += n,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => std::thread::yield_now(),
                Err(e) => panic!("read: {e}"),
            }
        }
        assert_eq!(&buf[..got], expected);
    }

    #[test]
    fn preserves_all_256_bytes_in_both_directions_and_restores_after_original_close() {
        for input in [true, false] {
            let mut pair = Pair::new();
            let mut file = pair.open(input);
            let initial = Settings::read(&file).unwrap();
            let original_flags = flags(&file);
            let guard = Guard::install(&file).unwrap();
            let raw = Settings::read(&pair.slave).unwrap();
            assert_eq!((raw.input, raw.output, raw.local), (0, 0, 0));
            assert_eq!((raw.cc[VMIN], raw.cc[VTIME]), (1, 0));
            assert_ne!(raw.ospeed, 0);
            assert_eq!((raw.ispeed, raw.ospeed), (initial.ispeed, initial.ospeed));
            // Darwin records the history of an advisory lock (FWASLOCKED)
            // in F_GETFL even after LOCK_UN. Access and nonblocking flags
            // must remain intact. The test below checks the real lock.
            let historical = if cfg!(target_os = "macos") { 0x4000 } else { 0 };
            assert_eq!(flags(&file) & !historical, original_flags & !historical);
            assert_eq!(
                file.read(&mut [0]).unwrap_err().kind(),
                io::ErrorKind::WouldBlock
            );
            let mut frame = vec![0x7e, 6, 1, 2, 0];
            frame.extend(0..=255);
            frame.extend(0..=255);
            frame.push(0xe7);
            pair.master.write_all(&frame).unwrap();
            receive(&file, &frame);
            if !input {
                file.write_all(&frame).unwrap();
                receive(&pair.master, &frame);
            }
            drop(file);
            std::thread::spawn(move || drop(guard)).join().unwrap();
            assert_eq!(Settings::read(&pair.slave).unwrap(), initial);
        }
    }

    #[test]
    fn cooperative_lock_checks_other_opens_and_duplicate_handles_without_unlocking_them() {
        let pair = Pair::new();
        let file = pair.open(false);
        let second = pair.open(true);
        let before = Settings::read(&pair.slave).unwrap();
        lock(&second, LOCK_EX | LOCK_NB).unwrap();
        assert_eq!(
            Guard::install(&file).err().unwrap().kind(),
            io::ErrorKind::WouldBlock
        );
        assert_eq!(Settings::read(&file).unwrap(), before);
        assert!(lock(&file, LOCK_EX | LOCK_NB).is_err());
        lock(&second, LOCK_UN).unwrap();
        let guard = Guard::install(&file).unwrap();
        for peer in [&second, &file.try_clone().unwrap()] {
            assert_eq!(
                Guard::install(peer).err().unwrap().kind(),
                io::ErrorKind::WouldBlock
            );
        }
        assert!(lock(&second, LOCK_EX | LOCK_NB).is_err());
        drop(guard);
        assert_eq!(Settings::read(&file).unwrap(), before);
        let other = Guard::install(&second).unwrap();
        drop(other);
        assert_eq!(Settings::read(&file).unwrap(), before);
    }

    #[test]
    fn failed_readback_rolls_back_and_releases_the_claim() {
        let pair = Pair::new();
        let file = pair.open(true);
        let before = Settings::read(&file).unwrap();
        assert_ne!(before, before.binary().unwrap());
        for mismatch in [true, false] {
            let attempt = Guard::install_checked(&file, |fd| {
                assert_eq!(Settings::read(fd).unwrap(), before.binary().unwrap());
                if mismatch {
                    Ok(before)
                } else {
                    Err(io::Error::other("read interrupted"))
                }
            });
            assert!(attempt.is_err());
            assert_eq!(Settings::read(&pair.slave).unwrap(), before);
            lock(&pair.slave, LOCK_EX | LOCK_NB).unwrap();
            lock(&pair.slave, LOCK_UN).unwrap();
        }
        drop(Guard::install(&file).unwrap());
    }

    #[test]
    fn format_flags_keep_both_speeds_and_last_close_behavior() {
        // CS7, parity, two stop bits, modem flow and HUPCL. On Linux
        // use BOTHER for both speeds. Only HUPCL and rates should remain.
        #[cfg(target_os = "macos")]
        let (control, wanted) = (0x001f_7600, 0xcb00);
        #[cfg(target_os = "linux")]
        let (control, wanted) = (0xd000_1760, 0x1000_1cb0);
        let initial = Settings {
            input: Word::MAX,
            output: Word::MAX,
            control,
            local: Word::MAX,
            #[cfg(target_os = "linux")]
            line: 0,
            cc: [0xa5; NCCS],
            ispeed: 153_600,
            ospeed: 250_000,
        };
        let raw = initial.binary().unwrap();
        assert_eq!(raw.control, wanted);
        assert_eq!((raw.ispeed, raw.ospeed), (153_600, 250_000));
        assert_eq!((raw.input, raw.output, raw.local), (0, 0, 0));
        let mut cc = initial.cc;
        cc[VMIN] = 1;
        cc[VTIME] = 0;
        assert_eq!(raw.cc, cc);
        assert_eq!(raw.binary().unwrap(), raw);
        #[cfg(target_os = "linux")]
        {
            let mut invalid = initial;
            invalid.control &= !CBAUD;
            assert!(invalid.binary().is_err());
            invalid = initial;
            invalid.line = 1;
            assert!(invalid.binary().is_err());
        }
    }

    #[test]
    fn changing_mode_keeps_queued_input_and_rejects_zero_baud() {
        let mut pair = Pair::new();
        let file = pair.open(true);
        let mut before = Settings::read(&file).unwrap().binary().unwrap();
        let mut stopped = before;
        stopped.ospeed = 0;
        assert!(stopped.binary().is_err());
        // Two non-canonical settings, to test buffering independently of
        // the kernel's handling of lines pending a canonical transition.
        before.cc[VMIN] = 2;
        before.cc[VTIME] = 3;
        before.apply(&file).unwrap();
        pair.master.write_all(b"before").unwrap();
        let guard = Guard::install(&file).unwrap();
        receive(&file, b"before");
        pair.master.write_all(b"after").unwrap();
        drop(guard);
        assert_eq!(Settings::read(&file).unwrap(), before);
        receive(&file, b"after");
    }
}
